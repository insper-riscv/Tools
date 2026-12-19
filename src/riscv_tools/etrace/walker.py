"""O avanço instrução a instrução pelo binário.

É o `next_pc` do capítulo do decodificador na especificação: dado o que
os pacotes informaram, diz qual é a instrução seguinte.
"""

from dataclasses import dataclass

from riscv_tools.etrace.history import Predictor, ReturnStack, TargetCache
from riscv_tools.etrace.parameters import EncoderParameters
from riscv_tools.etrace.payload import Report
from riscv_tools.trace_common.instruction import Instruction, Kind
from riscv_tools.trace_common.program import Program

_JALR = 0x67
# `funct3` e quadrante de uma comprimida, e os do `cm.popret`.
_C_FUNCT3 = 0xE003
_C_POPRET = 0xA002
# `branch_fmt` sem endereço e com endereço num desvio mal previsto.
_FAILED_WITHOUT_ADDRESS = 0
_FAILED_WITH_ADDRESS = 3


@dataclass
class Cursor:
    """Onde o decodificador está.

    Parameters
    ----------
    pc : int
        Instrução atual.
    last_pc : int or None
        Instrução anterior.
    address : int
        Último endereço informado pelo trace.
    """

    pc: int = 0
    last_pc: int | None = None
    address: int = 0


@dataclass
class Branches:
    """Os resultados de desvio ainda não consumidos.

    Parameters
    ----------
    count : int
        Quantos desvios têm resultado.
    bits : int
        Bit 0 é o mais antigo; 0 é tomado.
    stop_at_last : bool
        O caminho termina no último desvio.
    use_predictor : bool
        Os próximos resultados saem do preditor.
    """

    count: int = 0
    bits: int = 0
    stop_at_last: bool = False
    use_predictor: bool = False

    def append(self, bits: int, count: int) -> None:
        """Acrescenta resultados depois dos que já há.

        Parameters
        ----------
        bits : int
            Mapa dos novos desvios.
        count : int
            Quantos são.
        """
        self.bits |= bits << self.count
        self.count += count


@dataclass(init=False)
class Returns:
    """O retorno implícito.

    Parameters
    ----------
    stack : ReturnStack
        Endereços de retorno.
    """

    stack: ReturnStack
    # Retornos desde o último desvio ou pacote.
    count: int
    # Destino previsto do retorno em que o PC está.
    target: int | None

    def __init__(self, stack: ReturnStack) -> None:
        self.stack = stack
        self.count = 0
        self.target = None


@dataclass(init=False)
class Walker:
    """O PC reconstruído e o que falta consumir.

    Parameters
    ----------
    program : Program
        O programa que rodou.
    parameters : EncoderParameters
        Os parâmetros do codificador.
    """

    program: Program
    parameters: EncoderParameters
    cursor: Cursor
    branches: Branches
    returns: Returns
    predictor: Predictor
    cache: TargetCache

    def __init__(
        self, program: Program, parameters: EncoderParameters
    ) -> None:
        self.program = program
        self.cursor = Cursor()
        self.branches = Branches()
        self.configure(parameters)

    def configure(self, parameters: EncoderParameters) -> None:
        """Troca os parâmetros e zera o estado repetido.

        Parameters
        ----------
        parameters : EncoderParameters
            Os parâmetros do pacote de apoio.
        """
        self.parameters = parameters
        self.returns = Returns(ReturnStack(parameters))
        self.predictor = Predictor(parameters)
        self.cache = TargetCache(parameters)

    def at(self, address: int) -> Instruction:
        """Dá a instrução de um endereço do programa.

        Parameters
        ----------
        address : int
            O endereço.

        Returns
        -------
        Instruction
            A instrução.
        """
        return self.program.instruction(address)

    def pending(self, address: int) -> bool:
        """Diz se sobram desvios antes de um endereço.

        Parameters
        ----------
        address : int
            O endereço informado.

        Returns
        -------
        bool
            Falta consumir algum desvio além do do próprio endereço.
        """
        return self.branches.count != int(self.at(address).is_branch)

    def pending_returns(self, packet: Report | None) -> bool:
        """Diz se faltam retornos implícitos antes do informado.

        Parameters
        ----------
        packet : Report or None
            O pacote, ou `None` num formato 3.

        Returns
        -------
        bool
            O pacote aponta um retorno mais adiante.
        """
        if packet is None or not packet.irreport:
            return False
        return len(self.returns.stack) > 0 and packet.irets > (
            self.returns.count
        )

    def failed(self, packet: Report | None) -> bool:
        """Diz se o pacote termina num desvio mal previsto.

        Parameters
        ----------
        packet : Report or None
            O pacote.

        Returns
        -------
        bool
            É uma contagem sem endereço ou com `addr-fail`.
        """
        if packet is None or packet.predicted_count is None:
            return False
        wrong = (_FAILED_WITHOUT_ADDRESS, _FAILED_WITH_ADDRESS)
        return packet.branch_format in wrong

    def predicted(self, packet: Report | None) -> bool:
        """Dá o resultado que o preditor atribui ao desvio atual.

        Parameters
        ----------
        packet : Report or None
            O pacote em curso.

        Returns
        -------
        bool
            Tomado ou não.
        """
        taken = self.predictor.predict(self.cursor.pc)
        wrong = (
            packet is not None and packet.branch_format == _FAILED_WITH_ADDRESS
        )
        return not taken if self.branches.count == 1 and wrong else taken

    def hold(self, packet: Report) -> None:
        """Guarda no mapa o resultado do desvio atual, não executado.

        O preditor só vale para o pacote em curso, e o caminho pode
        acabar antes de executar o último desvio que ele contou.

        Parameters
        ----------
        packet : Report
            O pacote com a contagem do preditor.
        """
        taken = self.predicted(packet)
        if packet.branch_format == _FAILED_WITHOUT_ADDRESS:
            taken = not taken
        self.branches.bits = int(not taken)
        self.branches.use_predictor = False

    def _take(self, packet: Report | None) -> bool:
        """Consome o resultado do desvio atual."""
        branches = self.branches
        if not branches.count:
            raise ValueError(
                f"cannot resolve the branch at {self.cursor.pc:#x}"
            )
        if branches.use_predictor:
            taken = self.predicted(packet)
        else:
            taken = not branches.bits & 1
            branches.bits >>= 1
            branches.use_predictor = (
                packet is not None and packet.predicted_count is not None
            )
        if self.parameters.branch_prediction:
            self.predictor.update(self.cursor.pc, taken)
        branches.count -= 1
        return taken

    def _sequential(self, insn: Instruction) -> int | None:
        """Dá o destino de um salto inferível em sequência."""
        last = self.cursor.last_pc
        if not self.parameters.sequential_jump or last is None:
            return None
        # Só um salto por registrador: o `cm.popret` tira o destino da
        # pilha em memória.
        popret = insn.word & _C_FUNCT3 == _C_POPRET
        if insn.kind is not Kind.INDIRECT or popret:
            return None
        previous = self.at(last)
        if not previous.upper or insn.rs1 != previous.rd:
            return None
        base = last if previous.upper == "auipc" else 0
        # O `jalr` zera o bit 0 do destino.
        return (base + previous.offset + insn.offset) & ~1

    def _implicit(
        self, insn: Instruction, packet: Report | None
    ) -> int | None:
        """Dá o destino de um retorno que o trace omitiu."""
        if not self.parameters.implicit_return or not insn.is_return:
            return None
        mispredicted = (
            packet is not None
            and packet.irreport
            and not self.pending(self.cursor.address)
            and packet.irets == self.returns.count - 1
        )
        return None if mispredicted else self.returns.target

    def _uninferable(self, packet: Report | None, trap: bool) -> None:
        """Vai ao endereço informado por um salto não inferível."""
        address = self.cursor.address
        if self.branches.stop_at_last and not self.at(address).is_branch:
            raise ValueError(f"unexpected jump at {self.cursor.pc:#x}")
        self.cursor.pc = address
        reported = packet is not None and packet.irreport
        if not trap and (not reported or address != self.returns.target):
            self.cache.update(address)

    def _jump(self, insn: Instruction) -> bool:
        """Segue um salto com o destino no binário."""
        # O `jalr` com base `x0` tem destino absoluto.
        absolute = insn.word & 0x7F == _JALR
        target = insn.offset & ~1 if absolute else insn.offset + self.cursor.pc
        target &= (1 << self.parameters.address_width) - 1
        # Um salto para si mesmo nunca avança.
        stuck = target == self.cursor.pc
        self.cursor.pc = target
        return stuck

    def _indirect(
        self, insn: Instruction, packet: Report | None, trap: bool
    ) -> bool:
        """Segue um salto cujo destino não está no binário."""
        sequential = self._sequential(insn)
        if sequential is not None:
            self.cursor.pc = sequential
            return False
        if insn.kind is Kind.TABLE_JUMP:
            raise ValueError(
                f"unknown jump table of {self.cursor.pc:#x}: the ELF has no"
                " __jvt_base$; give --option jvt=<address>"
            )
        target = self._implicit(insn, packet)
        if target is None:
            self._uninferable(packet, trap)
            return True
        # Um retorno implícito não entra no cache de destinos (3.2.7).
        self.cursor.pc = target
        return False

    def _branch(
        self, insn: Instruction, packet: Report | None, trap: bool
    ) -> bool:
        """Segue um desvio condicional."""
        if not trap:
            self.returns.count = 0
        step = insn.offset if self._take(packet) else insn.size
        self.cursor.pc += step
        return step == 0

    def _advance(
        self, insn: Instruction, packet: Report | None, trap: bool
    ) -> bool:
        """Muda o PC; volta verdadeiro no alvo de um salto informado."""
        if insn.kind is Kind.JUMP:
            return self._jump(insn)
        if insn.is_uninferable:
            return self._indirect(insn, packet, trap)
        if insn.is_branch:
            return self._branch(insn, packet, trap)
        self.cursor.pc += insn.size
        return False

    def arrive(self) -> None:
        """Empilha ou desempilha na instrução que acabou de chegar."""
        insn = self.at(self.cursor.pc)
        returns = self.returns
        if insn.is_call:
            returns.stack.push(self.cursor.pc + insn.size)
        returns.target = None
        if insn.is_return and len(returns.stack) > 0:
            returns.target = returns.stack.pop()
            returns.count += 1

    def step(self, packet: Report | None, trap: bool = False) -> bool:
        """Avança uma instrução.

        Parameters
        ----------
        packet : Report or None
            O pacote em curso, ou `None` num formato 3.
        trap : bool, optional
            O passo só localiza o `epc` de uma exceção.

        Returns
        -------
        bool
            Chegou ao destino informado de um salto não inferível.

        Raises
        ------
        ValueError
            O trace não casa com o programa.
        """
        here = self.cursor.pc
        stop = self._advance(self.at(here), packet, trap)
        self.cursor.pc &= (1 << self.parameters.address_width) - 1
        if not trap:
            self.arrive()
        self.cursor.last_pc = here
        return stop
