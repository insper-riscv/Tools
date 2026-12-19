"""Programas e atalhos dos testes do decodificador da N-Trace."""

from typing import override

from riscv_tools import ntrace
from riscv_tools.ntrace import Message, Tcode
from riscv_tools.trace_common.events import Event, Retired
from riscv_tools.trace_common.instruction import Instruction, Kind
from riscv_tools.trace_common.program import Program


class Listing(Program):
    """Um programa dado instrução por instrução."""

    def __init__(self, *code: Instruction) -> None:
        """Indexa as instruções pelo endereço.

        Parameters
        ----------
        *code : Instruction
            As instruções do programa.
        """
        super().__init__([])
        self.code = {item.address: item for item in code}

    def addresses(self) -> list[int]:
        """Os endereços do programa.

        Returns
        -------
        list[int]
            Em ordem crescente.
        """
        return sorted(self.code)

    @override
    def instruction(self, address: int) -> Instruction:
        """Dá a instrução de um endereço.

        Parameters
        ----------
        address : int
            O endereço.

        Returns
        -------
        Instruction
            A instrução.

        Raises
        ------
        ValueError
            O endereço está fora do programa.
        """
        if address not in self.code:
            raise ValueError(f"no code at address {address:#x}")
        return self.code[address]


def plain(address: int, size: int = 4) -> Instruction:
    """Uma instrução que não muda o fluxo.

    Returns
    -------
    Instruction
        A instrução.
    """
    return Instruction(address, 0, size)


def branch(address: int, target: int) -> Instruction:
    """Um desvio condicional.

    Returns
    -------
    Instruction
        A instrução.
    """
    return Instruction(address, 0, 4, Kind.BRANCH, target - address)


def jump(address: int, target: int, rd: int = 0) -> Instruction:
    """Um salto direto, chamada quando ``rd`` é 1.

    Returns
    -------
    Instruction
        A instrução.
    """
    return Instruction(address, 0x6F, 4, Kind.JUMP, target - address, rd)


def register_jump(
    address: int, rs1: int = 10, rd: int = 0, offset: int = 0
) -> Instruction:
    """Um salto por registrador.

    Returns
    -------
    Instruction
        A instrução.
    """
    return Instruction(address, 0x67, 4, Kind.INDIRECT, offset, rd, rs1)


# O código do exemplo de I-CNT da especificação.
SPEC_CODE = Listing(
    plain(0x100, 2),
    branch(0x102, 0x200),
    plain(0x106),
    branch(0x10A, 0x300),
    plain(0x10E, 2),
    plain(0x110),
    plain(0x114, 2),
    plain(0x200, 2),
    plain(0x202, 2),
    plain(0x300),
    plain(0x304, 2),
)


def message(tcode: Tcode, **fields: int) -> Message:
    """Monta uma mensagem a partir dos campos.

    Parameters
    ----------
    tcode : Tcode
        Tipo da mensagem.
    **fields : int
        Campos; ``src`` e ``tstamp`` são os da mensagem.

    Returns
    -------
    Message
        Mensagem pronta para codificar ou decodificar.
    """
    src = fields.pop("src", 0)
    tstamp = fields.pop("tstamp", None)
    return Message(tcode, fields, src, tstamp)


def start(address: int, **extra: int) -> Message:
    """Sincronização de início no endereço.

    Returns
    -------
    Message
        ProgTraceSync com SYNC 3.
    """
    return message(
        Tcode.PROG_TRACE_SYNC, sync=3, icnt=0, faddr=address >> 1, **extra
    )


def stop(icnt: int, hist: int | None = None) -> Message:
    """Correlação de entrada no modo de depuração.

    Returns
    -------
    Message
        ProgTraceCorrelation com EVCODE 0.
    """
    fields = {"evcode": 0, "cdf": 0, "icnt": icnt}
    if hist is not None:
        fields.update(cdf=1, hist=hist)
    return message(Tcode.PROG_TRACE_CORRELATION, **fields)


def stream(messages: list[Message], src_bits: int = 0) -> bytes:
    """Codifica as mensagens num fluxo.

    Returns
    -------
    bytes
        O fluxo.
    """
    return b"".join(ntrace.build_message(item, src_bits) for item in messages)


def events(
    program: Program,
    messages: list[Message],
    options: ntrace.Options | None = None,
) -> list[Event]:
    """Codifica, decodifica e devolve o que foi reconstruído.

    Returns
    -------
    list[Event]
        Eventos em ordem.
    """
    return list(
        ntrace.reconstruct(
            ntrace.parse_stream(stream(messages)),
            program,
            options or ntrace.Options(),
        )
    )


def pcs(
    program: Program,
    messages: list[Message],
    options: ntrace.Options | None = None,
) -> list[int]:
    """Os endereços executados.

    Returns
    -------
    list[int]
        Endereços na ordem de execução.
    """
    found = events(program, messages, options)
    return [item.pc for item in found if isinstance(item, Retired)]
