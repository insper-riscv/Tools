"""Reconstrói o caminho executado a partir das mensagens da N-Trace."""

from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace

from riscv_tools.ntrace.framing import TraceError
from riscv_tools.ntrace.messages import Message, Tcode
from riscv_tools.trace_common.events import (
    Context,
    Event,
    Lost,
    Retired,
    Trap,
)
from riscv_tools.trace_common.instruction import (
    LINK_REGISTERS,
    Instruction,
    Kind,
)
from riscv_tools.trace_common.program import Program

_STACK_DEPTH = 32
# Acima do maior I-CNT da norma (22 bits), um caminho sem fim é erro.
_WALK_LIMIT = 1 << 22

_DIRECT_BRANCH = frozenset({Tcode.DIRECT_BRANCH, Tcode.DIRECT_BRANCH_SYNC})
# O opcode do jalr, cujo salto por x0 leva a um endereço absoluto.
_JALR = 0x67
_WIDE = 4
# B-TYPE: exceção ou interrupção, exceção e interrupção.
_INTERRUPT: Mapping[int, bool | None] = {1: None, 2: False, 3: True}


@dataclass(frozen=True)
class Options:
    """Os modos do codificador que mudam a decodificação.

    Attributes
    ----------
    xlen : int
        Largura dos endereços.
    implicit_return : bool
        Retornos previstos pela pilha não geram mensagem.
    sequential_jump : bool
        Salto por registrador carregado na instrução anterior não gera
        mensagem.
    all_jumps : bool
        Saltos diretos são informados como desvios tomados.
    extend_address : bool
        Os bits altos iguais do endereço não são transmitidos.
    jvt : int | None
        Base da tabela de saltos do Zcmt.
    stack_depth : int
        Entradas da pilha de retorno do codificador.
    """

    xlen: int = 32
    implicit_return: bool = False
    sequential_jump: bool = False
    all_jumps: bool = False
    extend_address: bool = False
    jvt: int | None = None
    stack_depth: int = _STACK_DEPTH


@dataclass
class _Path:
    """Onde a caminhada pelo programa está."""

    pc: int | None = None
    previous: Instruction | None = None
    history: bool = False
    bits: deque[bool] = field(default_factory=deque[bool])
    stack: deque[int] = field(default_factory=deque[int])


@dataclass
class _Link:
    """O que passa de uma mensagem para a seguinte."""

    address: int = 0
    pending: int = 0
    last_branch: Message | None = None
    time: int | None = None


class Reconstructor:
    """Estado do decodificador de um hart."""

    def __init__(self, program: Program, options: Options) -> None:
        """Começa sem sincronismo.

        Parameters
        ----------
        program : Program
            O código que foi executado.
        options : Options
            Modos ligados no codificador.
        """
        self.program = program
        self.options = options
        self._path = _Path(stack=deque[int](maxlen=options.stack_depth))
        self._link = _Link()

    @property
    def synchronized(self) -> bool:
        """Diz se o endereço atual é conhecido.

        Returns
        -------
        bool
            Verdadeiro entre uma sincronização e uma parada ou perda.
        """
        return self._path.pc is not None

    # Caminhada pelo programa.

    def _instruction(self, pc: int) -> Instruction:
        try:
            return self.program.instruction(pc)
        except ValueError as err:
            raise TraceError(str(err)) from err

    def _wrap(self, address: int) -> int:
        return address % (1 << self.options.xlen)

    def _push(self, insn: Instruction) -> None:
        if insn.is_call or _is_swap(insn):
            self._path.stack.append(self._wrap(insn.address + insn.size))

    def _predict(self, insn: Instruction) -> int | None:
        predicted = None
        returns = insn.is_return or _is_swap(insn)
        if self.options.implicit_return and returns and self._path.stack:
            predicted = self._path.stack.pop()
        if predicted is None and self.options.sequential_jump:
            predicted = _sequential(self._path.previous, insn)
        return predicted

    def _table_target(self, insn: Instruction) -> int | None:
        if self.options.jvt is None:
            return None
        size = self.program.xlen // 8
        entry = self.options.jvt + size * ((insn.word >> 2) & 0xFF)
        for base, data in self.program.segments:
            offset = entry - base
            if 0 <= offset <= len(data) - size:
                raw = data[offset : offset + size]
                return int.from_bytes(raw, "little") & ~1
        raise TraceError(f"{entry:#x}: entrada da tabela de saltos ausente")

    def _inferable(self, insn: Instruction) -> int | None:
        if insn.kind is Kind.TABLE_JUMP:
            return self._table_target(insn)
        if insn.kind is not Kind.JUMP:
            return None
        if insn.size == _WIDE and insn.word & 0x7F == _JALR:
            return self._wrap(insn.offset) & ~1
        return self._wrap(insn.address + insn.offset)

    def _branch(self, insn: Instruction, last_taken: bool) -> int:
        if self._path.bits:
            taken = self._path.bits.popleft()
        elif self._path.history:
            raise TraceError(f"{insn.address:#x}: desvio sem bit no HIST")
        else:
            taken = last_taken
        step = insn.offset if taken else insn.size
        return self._wrap(insn.address + step)

    def _next(self, insn: Instruction, last: bool, direct: bool) -> int | None:
        if insn.kind is Kind.OTHER:
            return self._wrap(insn.address + insn.size)
        if insn.kind is Kind.BRANCH:
            return self._branch(insn, last and direct)
        target = self._inferable(insn)
        if target is not None:
            if self.options.all_jumps and self._path.bits:
                self._path.bits.popleft()
            self._push(insn)
            return target
        predicted = self._predict(insn)
        self._push(insn)
        if last:
            return None
        if predicted is None:
            raise TraceError(
                f"{insn.address:#x}: salto indireto sem endereço no trace"
            )
        return predicted

    def _walk(self, icnt: int | None, direct: bool) -> Iterator[Retired]:
        """Percorre `icnt` meias-palavras, ou até o fim do histórico.

        Parameters
        ----------
        icnt : int | None
            Meias-palavras executadas, ou None para parar no último bit.
        direct : bool
            A mensagem termina num desvio tomado (modo BTM).

        Yields
        ------
        Retired
            Cada instrução percorrida.
        """
        done = 0
        while self._path.bits if icnt is None else done != icnt:
            pc = self._path.pc
            if pc is None:
                raise TraceError("caminho sem endereço de partida")
            insn = self._instruction(pc)
            done += insn.size // 2
            if done > (_WALK_LIMIT if icnt is None else icnt):
                raise TraceError(f"{pc:#x}: I-CNT não fecha numa instrução")
            yield Retired(pc)
            self._path.pc = self._next(insn, done == icnt, direct)
            self._path.previous = insn
        if icnt is None:
            self._link.pending -= done

    # Campos das mensagens.

    def _load_history(self, history: int) -> None:
        if history < 1:
            raise TraceError("HIST sem o bit de parada")
        count = history.bit_length() - 1
        self._path.bits = deque(
            bool(history >> bit & 1) for bit in range(count - 1, -1, -1)
        )

    def _address_of(self, message: Message) -> int | None:
        full = message.fields.get("faddr")
        value = message.fields.get("uaddr") if full is None else full
        if value is None:
            return None
        mask = (1 << self.options.xlen) - 1
        top = message.address_bits - 1
        # Sem nenhum bit transmitido não há o que estender.
        if self.options.extend_address and top >= 0 and value >> top & 1:
            value |= mask ^ ((1 << message.address_bits) - 1)
        value = (value << 1) & mask
        return value if full is not None else value ^ self._link.address

    def _tick(self, message: Message) -> None:
        if message.tstamp is None:
            return
        if message.is_sync:
            self._link.time = message.tstamp
        elif self._link.time is not None:
            self._link.time += message.tstamp

    # Uma função por tipo de mensagem.

    def _follow(self, message: Message) -> Iterator[Retired]:
        """Percorre o trecho que a mensagem descreve.

        Yields
        ------
        Retired
            Cada instrução percorrida.
        """
        self._path.history = "hist" in message.fields
        if self._path.history:
            self._load_history(message.fields["hist"])
        icnt = message.fields["icnt"] + self._link.pending
        if icnt < 0:
            raise TraceError("I-CNT menor que o já percorrido")
        self._link.pending = 0
        yield from self._walk(icnt, message.tcode in _DIRECT_BRANCH)
        if self._path.bits:
            raise TraceError("sobraram desvios no HIST")
        if message.tcode == Tcode.DIRECT_BRANCH and not self._jumped():
            raise TraceError("DirectBranch sem desvio no fim do trecho")

    def _jumped(self) -> bool:
        kinds = {Kind.BRANCH, Kind.JUMP, Kind.TABLE_JUMP}
        return (
            self._path.previous is not None
            and self._path.previous.kind in kinds
        )

    def _land(self, address: int, message: Message, repeated: bool) -> None:
        # Na repetição o destino é o mesmo, sem um novo XOR.
        if not repeated:
            self._link.address = address
        self._path.pc = self._link.address
        if message.is_sync:
            self._path.stack.clear()
            self._path.previous = None
            self._link.pending = 0

    def _run(self, message: Message, repeated: bool) -> Iterator[Event]:
        """Trata uma mensagem de desvio, sincronização ou correlação.

        Yields
        ------
        Event
            As instruções percorridas e o trap informado.
        """
        address = self._address_of(message)
        if self.synchronized:
            yield from self._follow(message)
        elif not message.is_sync:
            return
        interrupted = self._path.pc
        if address is not None:
            self._land(address, message, repeated)
        kind = message.fields.get("btype")
        if kind:
            yield Trap(None, _INTERRUPT[kind], 0, interrupted)

    def _branch_message(self, message: Message) -> Iterator[Event]:
        self._link.last_branch = None if message.is_sync else message
        yield from self._run(message, repeated=False)

    def _repeat(self, message: Message) -> Iterator[Event]:
        previous = self._link.last_branch
        if not self.synchronized:
            return
        if previous is None:
            raise TraceError("RepeatBranch sem mensagem anterior")
        for _ in range(message.fields["bcnt"]):
            yield from self._run(replace(previous, tstamp=None), repeated=True)

    def _resource_full(self, message: Message) -> Iterator[Event]:
        code = message.fields["rcode"]
        data = message.fields["rdata"]
        if not self.synchronized:
            return
        if code == 0:
            self._link.pending += data
        elif code in {1, 2}:
            for _ in range(message.fields.get("hrepeat", 1)):
                self._path.history = True
                self._load_history(data)
                yield from self._walk(None, direct=False)

    def _stop(self, message: Message) -> Iterator[Event]:
        yield from self._run(message, repeated=False)
        self._path.pc = None

    def _ownership(self, message: Message) -> Iterator[Event]:
        # PROCESS: FORMAT (2 bits), PRV (2), V (1) e CONTEXT.
        process = message.fields["process"]
        yield Context((process >> 2) & 3, process >> 5, self._link.time)

    def _lost(self, message: Message) -> Iterator[Event]:
        self._path.pc = None
        self._link.pending = 0
        self._link.last_branch = None
        self._path.stack.clear()
        code = message.fields["ecode"]
        yield Lost(f"encoder overflow, ECODE {code:#x}")

    def feed(self, message: Message) -> Iterator[Event]:
        """Processa a próxima mensagem do hart.

        Parameters
        ----------
        message : Message
            Mensagem na ordem do fluxo.

        Yields
        ------
        Event
            Instruções executadas e avisos, em ordem.
        """
        self._tick(message)
        handlers: Mapping[int, Callable[[Message], Iterator[Event]]] = {
            Tcode.OWNERSHIP: self._ownership,
            Tcode.DIRECT_BRANCH: self._branch_message,
            Tcode.INDIRECT_BRANCH: self._branch_message,
            Tcode.ERROR: self._lost,
            Tcode.PROG_TRACE_SYNC: self._branch_message,
            Tcode.DIRECT_BRANCH_SYNC: self._branch_message,
            Tcode.INDIRECT_BRANCH_SYNC: self._branch_message,
            Tcode.RESOURCE_FULL: self._resource_full,
            Tcode.INDIRECT_BRANCH_HIST: self._branch_message,
            Tcode.INDIRECT_BRANCH_HIST_SYNC: self._branch_message,
            Tcode.REPEAT_BRANCH: self._repeat,
            Tcode.PROG_TRACE_CORRELATION: self._stop,
        }
        # Os códigos reservados e do fabricante não mudam o fluxo.
        handler = handlers.get(message.tcode)
        if handler is not None:
            yield from handler(message)


def _is_swap(insn: Instruction) -> bool:
    return (
        insn.kind is Kind.INDIRECT
        and insn.rd in LINK_REGISTERS
        and insn.rs1 in LINK_REGISTERS
        and insn.rd != insn.rs1
    )


def _sequential(previous: Instruction | None, insn: Instruction) -> int | None:
    # O registrador do salto foi carregado pela instrução anterior.
    if (
        previous is None
        or not previous.upper
        or insn.kind is not Kind.INDIRECT
        or previous.rd != insn.rs1
    ):
        return None
    base = previous.address if previous.upper == "auipc" else 0
    return (base + previous.offset + insn.offset) & ~1


def reconstruct(
    messages: Iterable[Message],
    program: Program,
    options: Options,
    source: int = 0,
) -> Iterator[Event]:
    """Reconstrói o caminho de um hart.

    Parameters
    ----------
    messages : Iterable[Message]
        Mensagens do fluxo, de uma ou de várias fontes.
    program : Program
        O código executado.
    options : Options
        Modos ligados no codificador.
    source : int, optional
        Valor de SRC do hart, por padrão 0.

    Yields
    ------
    Event
        Instruções executadas e avisos, em ordem.
    """
    decoder = Reconstructor(program, options)
    for message in messages:
        if message.src == source:
            try:
                yield from decoder.feed(message)
            except TraceError as err:
                raise TraceError(
                    f"mensagem {message.name} no byte {message.offset}: {err}"
                ) from err
