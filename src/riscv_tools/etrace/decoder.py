"""O decodificador do trace de instruções da E-Trace 2.1.

Segue o capítulo do decodificador da especificação: cada pacote informa
um endereço, um mapa de desvios ou uma contagem, e o caminho até ele é
percorrido no binário.
"""

from collections.abc import Callable
from dataclasses import dataclass

from riscv_tools.etrace.parameters import EncoderParameters
from riscv_tools.etrace.payload import (
    ENDED_NOT_REPORTED,
    MAP_BRANCHES,
    NO_CHANGE,
    TRACE_LOST,
    Instruction,
    Report,
    Support,
    Synchronization,
)
from riscv_tools.etrace.walker import Walker
from riscv_tools.trace_common.events import (
    Context,
    Event,
    Lost,
    Retired,
    Trap,
)
from riscv_tools.trace_common.instruction import Kind
from riscv_tools.trace_common.program import Program

# Passos sem chegar ao endereço que denunciam um trace que não casa.
_STEP_LIMIT = 1 << 24
# `irets` com que o codificador informa um retorno só porque encheu.
_IRETS_FULL = 255
_VECTORED = 1
_START = 0
_TRAP = 1
_CONTEXT = 2


@dataclass
class Progress:
    """Em que ponto do trace o decodificador está.

    Parameters
    ----------
    started : bool
        Já houve uma sincronização.
    inferred : bool
        O endereço foi alcançado sem salto não inferível e pode não ser
        o final.
    skipped : int
        Pacotes anteriores à primeira sincronização.
    time : int or None
        Tempo do envelope do pacote em curso.
    """

    started: bool = False
    inferred: bool = False
    skipped: int = 0
    time: int | None = None


@dataclass(init=False)
class Decoder:
    """Reconstrói a execução, um pacote de cada vez.

    Parameters
    ----------
    program : Program
        O programa que rodou.
    parameters : EncoderParameters
        Os parâmetros até o primeiro pacote de apoio.
    adjust : Callable, optional
        O que se aplica aos parâmetros de cada pacote de apoio, como as
        opções da linha de comando.
    """

    walker: Walker
    progress: Progress
    _previous: Instruction | None
    # `epc` de uma exceção que venha antes de o tratador rodar.
    _epc: int | None
    _context: Context | None
    _events: list[Event]
    _adjust: Callable[[EncoderParameters], EncoderParameters]

    def __init__(
        self,
        program: Program,
        parameters: EncoderParameters,
        adjust: Callable[[EncoderParameters], EncoderParameters] | None = None,
    ) -> None:
        self._adjust = adjust or (lambda found: found)
        self.walker = Walker(program, self._adjust(parameters))
        self.progress = Progress()
        self._previous = None
        self._epc = None
        self._context = None
        self._events = []

    @property
    def parameters(self) -> EncoderParameters:
        """Os parâmetros em vigor."""
        return self.walker.parameters

    def feed(
        self, packet: Instruction, time: int | None = None
    ) -> list[Event]:
        """Processa um pacote.

        Parameters
        ----------
        packet : Support or Synchronization or Report
            O pacote.
        time : int or None, optional
            O carimbo de tempo do envelope dele.

        Returns
        -------
        list of Event
            O que ele acrescenta à execução.

        Raises
        ------
        ValueError
            O pacote não casa com o programa.
        """
        self._events = []
        self.progress.time = time
        self.walker.returns.count = 0
        self.walker.branches.use_predictor = False
        if isinstance(packet, Support):
            self._support(packet)
        elif isinstance(packet, Report):
            if self.progress.started:
                self._report(packet)
                self._previous = packet
            else:
                # Começo perdido numa RAM que deu a volta.
                self.progress.skipped += 1
        elif packet.subformat == _CONTEXT:
            self._note(packet, len(self._events))
        else:
            self._synchronize(packet)
            self._previous = packet
            self._report_skipped()
        if time is not None:
            self._stamp(time)
        return self._events

    def _report_skipped(self) -> None:
        """Informa, antes do que sincronizou, o que se perdeu."""
        if self.progress.started and self.progress.skipped:
            reason = "packets before the first synchronization"
            self._events.insert(0, Lost(f"{self.progress.skipped} {reason}"))
            self.progress.skipped = 0

    def _stamp(self, time: int) -> None:
        """Informa um tempo novo com o contexto atual."""
        last = self._context
        if last is None or last.time == time:
            return
        self._context = Context(last.privilege, last.context, time)
        self._events.insert(0, self._context)

    def _emit(self) -> None:
        """Registra a instrução do PC atual."""
        self._events.append(Retired(self.walker.cursor.pc))

    def _note(self, packet: Synchronization, position: int) -> None:
        """Informa uma mudança de privilégio, contexto ou tempo."""
        stamp = packet.time
        if stamp is None:
            stamp = self.progress.time
        context = Context(packet.privilege, packet.context, stamp)
        if context != self._context:
            self._context = context
            self._events.insert(position, context)

    def _support(self, packet: Support) -> None:
        """Aplica um pacote de apoio."""
        # No meio do trace o estado repetido do codificador continua.
        if packet.status != NO_CHANGE or not self.progress.started:
            self.walker.configure(self._adjust(packet.parameters))
        else:
            self.walker.parameters = self._adjust(packet.parameters)
        self._epc = None
        if packet.data_lost:
            self._events.append(Lost("the encoder dropped data packets"))
        if packet.status == NO_CHANGE:
            return
        self.progress.started = False
        if packet.status == TRACE_LOST:
            self.progress.inferred = False
            self._events.append(Lost("the encoder dropped packets"))
        elif packet.status == ENDED_NOT_REPORTED and self.progress.inferred:
            self._finish_loop()

    def _finish_loop(self) -> None:
        """Segue até o salto que repetiu o último endereço."""
        self.progress.inferred = False
        cursor = self.walker.cursor
        target = cursor.address
        cursor.address = cursor.pc
        previous = self._previous
        packet = previous if isinstance(previous, Report) else None
        for _ in range(_STEP_LIMIT):
            stop = self.walker.step(packet)
            self._emit()
            if stop:
                return
        raise ValueError(f"the trace never returns to {target:#x}")

    def _vector(self, packet: Synchronization) -> int:
        """Calcula o tratador quando o pacote o omite."""
        vector = self.parameters.trap_vector
        if vector is None:
            raise ValueError(
                "implicit exception needs --option trap-vector=<mtvec>"
            )
        base = vector & ~3
        if vector & 3 == _VECTORED and packet.interrupt:
            return base + 4 * packet.cause
        return base

    def _reported_address(self, packet: Synchronization) -> int:
        """Dá o endereço inteiro de um formato 3."""
        if packet.address is None:
            return self._vector(packet)
        return packet.address << self.parameters.address_lsb

    def _exception_address(self, packet: Synchronization) -> int:
        """Descobre o `epc` de uma exceção."""
        walker = self.walker
        reported = (packet.address or 0) << self.parameters.address_lsb
        if not self.progress.started:
            return reported
        insn = walker.at(walker.cursor.pc)
        if insn.is_uninferable and not packet.handler:
            return reported
        pending = self._epc
        self._epc = None if packet.handler else reported
        if pending is not None:
            return pending
        if insn.kind is not Kind.ENVIRONMENT:
            walker.step(None, trap=True)
        return walker.cursor.pc

    def _trap(self, packet: Synchronization) -> None:
        """Informa um trap."""
        epc = None
        if not packet.interrupt:
            epc = self._exception_address(packet)
        elif not packet.handler:
            # O tratador não chegou a rodar: uma exceção em seguida
            # tem este endereço como `epc`.
            self._epc = (packet.address or 0) << self.parameters.address_lsb
        self._events.append(
            Trap(packet.cause, packet.interrupt, packet.value, epc)
        )

    def _jump_to(self, address: int, packet: Synchronization) -> None:
        """Vai ao endereço de um formato 3."""
        previous = self._previous
        unreached = (
            isinstance(previous, Synchronization)
            and previous.subformat == _TRAP
            and not previous.handler
        )
        if (
            packet.subformat == _START
            and self.progress.started
            and not unreached
        ):
            self._follow(None, packet)
        else:
            self.walker.cursor.pc = address
            self._emit()
            self.walker.cursor.last_pc = address

    def _synchronize(self, packet: Synchronization) -> None:
        """Processa um formato 3 de início ou de trap."""
        if packet.subformat == _TRAP:
            self._trap(packet)
            if not packet.handler:
                return
        self._epc = None
        self.progress.inferred = False
        walker = self.walker
        address = self._reported_address(packet)
        walker.cursor.address = address
        if packet.subformat == _TRAP or not self.progress.started:
            walker.branches.count = 0
            walker.branches.bits = 0
        if walker.at(address).is_branch:
            walker.branches.append(packet.branch, 1)
        self._jump_to(address, packet)
        # O contexto novo vale a partir da instrução informada.
        self._note(packet, len(self._events) - 1)
        self._restart(packet)
        self.progress.started = True

    def _restart(self, packet: Synchronization) -> None:
        """Zera o estado repetido numa sincronização."""
        walker = self.walker
        clean = (
            not self.progress.started or not self.parameters.resync_disabled
        )
        if clean:
            walker.returns.stack.clear()
            walker.returns.target = None
            walker.predictor.clear()
            walker.cache.clear()
        if clean or packet.subformat == _TRAP:
            insn = walker.at(walker.cursor.pc)
            if insn.is_call:
                walker.returns.stack.push(walker.cursor.pc + insn.size)

    def _address(self, packet: Report) -> None:
        """Atualiza o endereço informado."""
        walker = self.walker
        cursor = walker.cursor
        if packet.address is not None:
            value = packet.address << self.parameters.address_lsb
            if not self.parameters.full_address:
                value += cursor.address
            cursor.address = value & ((1 << self.parameters.address_width) - 1)
        elif packet.cache_index is not None:
            cursor.address = walker.cache.lookup(packet.cache_index)
        else:
            walker.branches.stop_at_last = False
            return
        walker.branches.stop_at_last = walker.at(cursor.address).is_branch

    def _outcomes(self, packet: Report) -> None:
        """Recebe os resultados de desvio de um pacote."""
        branches = self.walker.branches
        if packet.predicted_count is not None:
            branches.use_predictor = not branches.count
            branches.stop_at_last = not packet.branch_format
            branches.count += packet.predicted_count + MAP_BRANCHES
            branches.count += int(self.walker.failed(packet))
        elif packet.branches is not None:
            if not packet.branches:
                branches.stop_at_last = True
            branches.append(packet.branch_map, packet.branches or MAP_BRANCHES)

    def _report(self, packet: Report) -> None:
        """Processa um formato 0, 1 ou 2."""
        self._address(packet)
        self._outcomes(packet)
        self._follow(packet, None)

    def _repeat(self, start: int) -> None:
        """Refaz o caminho até a segunda passagem pelo endereço."""
        walker = self.walker
        reported = walker.cursor.address
        walker.cursor.address = start
        # O trecho repetido não acaba no desvio do pacote novo.
        at_branch = walker.branches.stop_at_last
        walker.branches.stop_at_last = False
        last = self._previous
        stop = walker.step(last if isinstance(last, Report) else None)
        walker.branches.stop_at_last = at_branch
        walker.cursor.address = reported
        self._emit()
        if stop:
            self.progress.inferred = False
            walker.returns.count = int(walker.returns.target is not None)

    def _advance(self, packet: Report | None) -> tuple[bool, bool]:
        """Dá um passo; diz se parou e se faltam retornos."""
        walker = self.walker
        unreported = walker.pending_returns(packet)
        stop = walker.step(packet)
        self._emit()
        if not walker.at(walker.cursor.address).is_call:
            unreported = walker.pending_returns(packet)
        return stop, unreported

    def _on_last_branch(self) -> bool:
        """Diz se o PC é o desvio do último resultado que sobra."""
        walker = self.walker
        if walker.branches.count != 1:
            return False
        return walker.at(walker.cursor.pc).is_branch

    def _last_branch(self) -> bool:
        """Para no último desvio do mapa, ainda não executado."""
        branches = self.walker.branches
        if not branches.stop_at_last or not self._on_last_branch():
            return False
        branches.stop_at_last = False
        return True

    def _at_sync(self, sync: Synchronization) -> bool:
        """Fim do caminho até o endereço de um formato 3."""
        walker = self.walker
        last = walker.at(walker.cursor.last_pc or 0)
        if last.kind is Kind.TRAP_RETURN or self._context is None:
            return True
        return sync.privilege == self._context.privilege

    def _at_report(self, packet: Report) -> bool:
        """Fim do caminho até um endereço sem salto não inferível."""
        walker = self.walker
        if walker.branches.stop_at_last:
            return False
        if packet.notify:
            return True
        last = walker.at(walker.cursor.last_pc or 0)
        # Um retorno omitido pelo trace, informado por outro motivo.
        counted = packet.irreport and walker.returns.count == packet.irets
        if last.is_return and counted:
            # Com a pilha vazia, o mesmo pacote descreve um retorno
            # adiante, não previsto, que volta a este endereço: a
            # parada fica provisória até o pacote seguinte.
            empty = not walker.returns.stack
            self.progress.inferred = empty and packet.irets < _IRETS_FULL
            return True
        if last.is_uninferable or packet.updiscon:
            return False
        self.progress.inferred = True
        return True

    def _reached(
        self, packet: Report | None, sync: Synchronization | None
    ) -> bool:
        """Decide se o PC é o fim do pacote."""
        walker = self.walker
        cursor = walker.cursor
        if cursor.pc != cursor.address or walker.pending(cursor.pc):
            return False
        if sync is not None:
            return self._at_sync(sync)
        return packet is not None and self._at_report(packet)

    def _arrived(
        self,
        stop: bool,
        unreported: bool,
        packet: Report | None,
        sync: Synchronization | None,
    ) -> bool:
        """Diz se o passo chegou ao destino ou ao endereço do pacote."""
        walker = self.walker
        if stop:
            if walker.branches.count and walker.pending(walker.cursor.pc):
                raise ValueError(f"unused branches at {walker.cursor.pc:#x}")
            return True
        return not unreported and self._reached(packet, sync)

    def _finished(
        self,
        stop: bool,
        unreported: bool,
        packet: Report | None,
        sync: Synchronization | None,
    ) -> bool:
        """Diz se o passo dado encerra o pacote."""
        done = self._last_branch() or self._arrived(
            stop, unreported, packet, sync
        )
        if (
            done
            and packet is not None
            and packet.predicted_count is not None
            and self._on_last_branch()
        ):
            self.walker.hold(packet)
        return done

    def _follow(
        self, packet: Report | None, sync: Synchronization | None
    ) -> None:
        """Percorre o binário até o que o pacote informa."""
        start = self.walker.cursor.pc
        for _ in range(_STEP_LIMIT):
            if self.progress.inferred:
                self._repeat(start)
                continue
            stop, unreported = self._advance(packet)
            if self._finished(stop, unreported, packet, sync):
                return
        target = self.walker.cursor.address
        raise ValueError(f"the trace never reaches {target:#x}")
