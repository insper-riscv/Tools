"""Ajuda dos testes da E-Trace: vetores e montagem de pacotes."""

import json
from pathlib import Path
from typing import Any, Self, cast

from support import check_equal

from riscv_tools.etrace.decoder import Decoder
from riscv_tools.etrace.parameters import EncoderParameters
from riscv_tools.etrace.payload import Report, Support, Synchronization
from riscv_tools.trace_common.events import Retired, Trap
from riscv_tools.trace_common.program import Program

VECTORS = Path(__file__).parent / "fixtures/etrace/riscv_etrace_vectors.json"
# Bits 1 e 0 de uma instrução de 32 bits.
_WIDE = 3
_BRANCH_FUNCT3 = {"beq": 0, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}
_FIXED = {
    "COMPRESSED": 0x0001,
    "UNCOMPRESSED": 0x00000013,
    "ecall": 0x00000073,
    "mret": 0x30200073,
    "wfi": 0x10500073,
    "fence_i": 0x0000100F,
}
# Bit da instrução para bit do imediato, nos formatos CJ e CB.
_CJ = (
    (12, 11),
    (11, 4),
    (10, 9),
    (9, 8),
    (8, 10),
    (7, 6),
    (6, 7),
    (5, 3),
    (4, 2),
    (3, 1),
    (2, 5),
)
_CB = ((12, 8), (11, 4), (10, 3), (6, 7), (5, 6), (4, 2), (3, 1), (2, 5))


def _scatter(value: int, table: tuple[tuple[int, int], ...]) -> int:
    """Espalha os bits de um imediato comprimido."""
    word = 0
    for where, what in table:
        word |= (value >> what & 1) << where
    return word


def _branch(kind: str, args: list[int]) -> int:
    """Monta um desvio de 32 bits."""
    rs1, rs2, offset = args
    return (
        0x63
        | _BRANCH_FUNCT3[kind] << 12
        | rs1 << 15
        | rs2 << 20
        | (offset >> 12 & 1) << 31
        | (offset >> 5 & 63) << 25
        | (offset >> 1 & 15) << 8
        | (offset >> 11 & 1) << 7
    )


def _jal(args: list[int]) -> int:
    """Monta um `jal`."""
    rd, offset = args
    return (
        0x6F
        | rd << 7
        | (offset >> 20 & 1) << 31
        | (offset >> 1 & 1023) << 21
        | (offset >> 11 & 1) << 20
        | (offset >> 12 & 255) << 12
    )


def _compressed(kind: str, args: list[int]) -> int:
    """Monta os saltos e desvios de 16 bits."""
    if kind == "c_jr":
        return 0x8002 | args[0] << 7
    if kind in ("c_j", "c_jal"):
        funct3 = 5 if kind == "c_j" else 1
        return funct3 << 13 | 1 | _scatter(args[-1], _CJ)
    funct3 = 6 if kind == "c_beqz" else 7
    return funct3 << 13 | (args[0] - 8) << 7 | 1 | _scatter(args[-1], _CB)


def encode(kind: str, args: list[int]) -> int:
    """Monta a instrução que um vetor descreve.

    Parameters
    ----------
    kind : str
        O nome usado nos vetores.
    args : list of int
        Registradores e deslocamento.

    Returns
    -------
    int
        A codificação.
    """
    if kind in _FIXED:
        return _FIXED[kind]
    if kind in _BRANCH_FUNCT3:
        return _branch(kind, args)
    if kind.startswith("c_"):
        return _compressed(kind, args)
    if kind == "jal":
        return _jal(args)
    if kind == "jalr":
        rd, rs1, offset = args
        return 0x67 | rd << 7 | rs1 << 15 | (offset & 0xFFF) << 20
    opcode = 0x17 if kind == "auipc" else 0x37
    return opcode | args[0] << 7 | (args[1] & 0xFFFFF000)


def program(items: list[list[Any]]) -> Program:
    """Monta o programa de um vetor.

    Parameters
    ----------
    items : list of list
        Endereço, nome e argumentos de cada instrução.

    Returns
    -------
    Program
        O programa.
    """
    parts: list[tuple[int, bytes]] = []
    for address, kind, args in sorted(items, key=lambda item: item[0]):
        word = encode(kind, args)
        data = word.to_bytes(4 if word & _WIDE == _WIDE else 2, "little")
        if parts and parts[-1][0] + len(parts[-1][1]) == address:
            parts[-1] = (parts[-1][0], parts[-1][1] + data)
        else:
            parts.append((address, data))
    return Program(parts)


def parameters(options: dict[str, Any]) -> EncoderParameters:
    """Dá os parâmetros que um vetor pede.

    Parameters
    ----------
    options : dict
        As anotações do vetor.

    Returns
    -------
    EncoderParameters
        Os parâmetros do decodificador.
    """
    extra = cast("dict[str, str]", options.get("params", {}))
    stack = extra.get("return_stack_size_p", "'0'").strip("'")
    return EncoderParameters(
        implicit_return="implicit_return" in options,
        return_stack_size=int(stack),
        iret_extension=options.get("iret_version") == "Extension",
        sequential_jump="sijump_p" in extra,
        full_address=options.get("address_mode") == "Full",
    )


def as_report(packet: object) -> Report:
    """Exige um formato 0, 1 ou 2.

    Parameters
    ----------
    packet : object
        O pacote lido.

    Returns
    -------
    Report
        O mesmo pacote.

    Raises
    ------
    AssertionError
        É de outro formato.
    """
    if not isinstance(packet, Report):
        raise AssertionError(f"not a report: {packet!r}")
    return packet


def as_support(packet: object) -> Support:
    """Exige um pacote de apoio.

    Parameters
    ----------
    packet : object
        O pacote lido.

    Returns
    -------
    Support
        O mesmo pacote.

    Raises
    ------
    AssertionError
        É de outro formato.
    """
    if not isinstance(packet, Support):
        raise AssertionError(f"not a support packet: {packet!r}")
    return packet


def _synchronization(raw: dict[str, Any]) -> Synchronization:
    """Monta um formato 3."""
    return Synchronization(
        raw["subformat"],
        raw["branch"],
        raw["privilege"],
        cause=raw.get("cause", 0),
        interrupt=raw.get("interrupt", False),
        handler=raw.get("handler", False),
        address=raw["address"] >> 1,
        value=raw.get("value", 0),
    )


def _report(raw: dict[str, Any]) -> Report:
    """Monta um formato 1 ou 2."""
    address = raw.get("address")
    if address is not None:
        address = (address >> 1) & (2**31 - 1)
    return Report(
        address=address,
        branches=raw.get("branches"),
        branch_map=raw.get("branch_map", 0),
        notify=raw.get("notify", False),
        updiscon=raw.get("updiscon", False),
        irreport=raw.get("irreport", False),
        irets=raw.get("irets", 0),
    )


def run_case(case: dict[str, Any], items: list[list[Any]]) -> None:
    """Confere um vetor, pacote por pacote.

    Parameters
    ----------
    case : dict
        O vetor.
    items : list of list
        As instruções do programa dele.
    """
    found = parameters(case["options"])
    decoder = Decoder(program(items), found)
    for step in case["steps"]:
        raw = step["packet"]
        packet: Support | Synchronization | Report
        if raw["type"] == "support":
            packet = Support(raw["enabled"], raw["status"], found)
        elif raw["type"] == "sync":
            packet = _synchronization(raw)
        else:
            packet = _report(raw)
        events = decoder.feed(packet)
        check_equal(
            [e.pc for e in events if isinstance(e, Retired)], step["pcs"]
        )
        # O `epc` de uma interrupção não sai do trace.
        if step["traps"] and not raw.get("interrupt"):
            epcs = [e.epc for e in events if isinstance(e, Trap)]
            check_equal(epcs, step["traps"])


def vectors() -> dict[str, Any]:
    """Lê os vetores do `riscv-etrace`.

    Returns
    -------
    dict
        `programs` e `cases`.
    """
    return cast("dict[str, Any]", json.loads(VECTORS.read_text("utf-8")))


class Bits:
    """Monta uma carga campo a campo, o primeiro no bit 0."""

    def __init__(self) -> None:
        self.value = 0
        self.width = 0

    def add(self, value: int, width: int) -> Self:
        """Acrescenta um campo.

        Parameters
        ----------
        value : int
            O campo; os bits além da largura são cortados.
        width : int
            A largura.

        Returns
        -------
        Bits
            O próprio objeto.
        """
        self.value |= (value & ((1 << width) - 1)) << self.width
        self.width += width
        return self

    def payload(self) -> bytes:
        """Estende o sinal até o byte inteiro e dá os bytes.

        Returns
        -------
        bytes
            A carga.
        """
        size = (self.width + 7) // 8
        value = self.value
        if value >> (self.width - 1):
            value |= -1 << self.width
        return (value & ((1 << size * 8) - 1)).to_bytes(size, "little")

    def packet(self) -> bytes:
        """Encapsula a carga, sem `srcID`, tempo nem `type`.

        Returns
        -------
        bytes
            Cabeçalho e carga.
        """
        data = self.payload()
        return len(data).to_bytes(1, "little") + data
