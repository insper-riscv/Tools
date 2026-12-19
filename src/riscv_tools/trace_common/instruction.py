"""O que um decodificador de trace precisa saber de uma instrução.

Só o fluxo de controle: se desvia, se o destino sai do binário, se é
chamada ou retorno. Cobre RV32 e RV64 com C, Zcmp e Zcmt.
"""

from enum import Enum
from typing import NamedTuple


class Kind(Enum):
    """Como a instrução muda o PC."""

    OTHER = 0
    BRANCH = 1
    # Salto com o destino no binário.
    JUMP = 2
    # Salto por registrador.
    INDIRECT = 3
    TRAP_RETURN = 4
    ENVIRONMENT = 5
    # `cm.jt` e `cm.jalt`, com o destino numa tabela na memória.
    TABLE_JUMP = 6


LINK_REGISTERS = (1, 5)
_UNINFERABLE = (
    Kind.INDIRECT,
    Kind.TRAP_RETURN,
    Kind.ENVIRONMENT,
    Kind.TABLE_JUMP,
)


class Instruction(NamedTuple):
    """Uma instrução do binário.

    Parameters
    ----------
    address : int
        Endereço da instrução.
    word : int
        Codificação, com 16 ou 32 bits.
    size : int
        Tamanho em bytes.
    kind : Kind
        Como ela muda o PC.
    offset : int
        Deslocamento do destino de um desvio ou salto, o imediato de um
        `jalr` ou o valor de um `lui` e de um `auipc`.
    rd : int
        Registrador destino de um salto, `lui` ou `auipc`.
    rs1 : int
        Registrador base de um salto por registrador.
    upper : str
        `lui` ou `auipc`; vazio nas demais.
    """

    address: int
    word: int
    size: int
    kind: Kind = Kind.OTHER
    offset: int = 0
    rd: int = 0
    rs1: int = 0
    upper: str = ""

    @property
    def is_branch(self) -> bool:
        """Diz se é um desvio condicional."""
        return self.kind is Kind.BRANCH

    @property
    def is_uninferable(self) -> bool:
        """Diz se o destino não sai do binário."""
        return self.kind in _UNINFERABLE

    @property
    def is_call(self) -> bool:
        """Diz se é uma chamada, sem contar a troca de corrotina."""
        if self.kind not in (Kind.JUMP, Kind.INDIRECT, Kind.TABLE_JUMP):
            return False
        if self.rd not in LINK_REGISTERS:
            return False
        swap = self.rs1 in LINK_REGISTERS and self.rs1 != self.rd
        return not (self.kind is Kind.INDIRECT and swap)

    @property
    def is_return(self) -> bool:
        """Diz se é um retorno de função."""
        if self.kind is not Kind.INDIRECT:
            return False
        return self.rs1 in LINK_REGISTERS and self.rd not in LINK_REGISTERS


def _signed(value: int, bits: int) -> int:
    """Lê um campo em complemento de dois."""
    return value - (1 << bits) if value >> (bits - 1) else value


def _bits(word: int, fields: tuple[tuple[int, int, int], ...]) -> int:
    """Junta os campos (bit na instrução, largura, bit no imediato)."""
    value = 0
    for source, width, target in fields:
        value |= ((word >> source) & ((1 << width) - 1)) << target
    return value


_B_IMMEDIATE = ((8, 4, 1), (25, 6, 5), (7, 1, 11), (31, 1, 12))
_J_IMMEDIATE = ((21, 10, 1), (20, 1, 11), (12, 8, 12), (31, 1, 20))
_CJ_IMMEDIATE = (
    (3, 3, 1),
    (11, 1, 4),
    (2, 1, 5),
    (7, 1, 6),
    (6, 1, 7),
    (9, 2, 8),
    (8, 1, 10),
    (12, 1, 11),
)
_CB_IMMEDIATE = ((3, 2, 1), (10, 2, 3), (2, 1, 5), (5, 2, 6), (12, 1, 8))
_ENVIRONMENT = (0x00000073, 0x00100073)
# `sret`, `mret`, `mnret` e `dret`.
_TRAP_RETURNS = (0x10200073, 0x30200073, 0x70200073, 0x7B200073)


def _wide(address: int, word: int) -> Instruction:
    """Decodifica uma instrução de 32 bits."""
    base = Instruction(address, word, 4)
    opcode = word & 0x7F
    rd = (word >> 7) & 31
    if opcode == 0x63:
        offset = _signed(_bits(word, _B_IMMEDIATE), 13)
        return base._replace(kind=Kind.BRANCH, offset=offset)
    if opcode == 0x6F:
        offset = _signed(_bits(word, _J_IMMEDIATE), 21)
        return base._replace(kind=Kind.JUMP, offset=offset, rd=rd)
    if opcode == 0x67:
        rs1 = (word >> 15) & 31
        offset = _signed(word >> 20, 12)
        # Com `x0` de base o destino é o próprio imediato.
        kind = Kind.INDIRECT if rs1 else Kind.JUMP
        return base._replace(kind=kind, offset=offset, rd=rd, rs1=rs1)
    if opcode in (0x37, 0x17):
        name = "lui" if opcode == 0x37 else "auipc"
        offset = _signed(word & 0xFFFFF000, 32)
        return base._replace(offset=offset, rd=rd, upper=name)
    if word in _ENVIRONMENT:
        return base._replace(kind=Kind.ENVIRONMENT)
    if word in _TRAP_RETURNS:
        return base._replace(kind=Kind.TRAP_RETURN)
    return base


def _quadrant_one(base: Instruction, xlen: int) -> Instruction:
    """Decodifica o quadrante 1 da extensão C."""
    word = base.word
    funct3 = word >> 13
    if funct3 == 0b101 or (funct3 == 0b001 and xlen == 32):
        offset = _signed(_bits(word, _CJ_IMMEDIATE), 12)
        rd = 1 if funct3 == 0b001 else 0
        return base._replace(kind=Kind.JUMP, offset=offset, rd=rd)
    if funct3 >= 0b110:
        offset = _signed(_bits(word, _CB_IMMEDIATE), 9)
        return base._replace(kind=Kind.BRANCH, offset=offset)
    rd = (word >> 7) & 31
    if funct3 == 0b011 and rd not in (0, 2):
        value = _bits(word, ((2, 5, 12), (12, 1, 17)))
        return base._replace(offset=_signed(value, 18), rd=rd, upper="lui")
    return base


def _quadrant_two(base: Instruction) -> Instruction:
    """Decodifica o quadrante 2: saltos por registrador e Zcm."""
    word = base.word
    funct3 = word >> 13
    if funct3 == 0b101:
        # `cm.popretz` e `cm.popret` terminam num retorno.
        if word >> 8 in (0xBC, 0xBE):
            return base._replace(kind=Kind.INDIRECT, rs1=1)
        if word >> 10 == 0b101000:
            link = 1 if (word >> 2) & 0xFF >= 32 else 0
            return base._replace(kind=Kind.TABLE_JUMP, rd=link)
        return base
    rs1 = (word >> 7) & 31
    if funct3 != 0b100 or (word >> 2) & 31:
        return base
    link = (word >> 12) & 1
    if rs1:
        return base._replace(kind=Kind.INDIRECT, rd=link, rs1=rs1)
    return base._replace(kind=Kind.ENVIRONMENT) if link else base


def decode(address: int, word: int, xlen: int = 32) -> Instruction:
    """Decodifica a instrução de um endereço.

    Parameters
    ----------
    address : int
        O endereço dela.
    word : int
        Os 32 bits a partir do endereço; uma comprimida usa os 16 baixos.
    xlen : int, optional
        32 ou 64.

    Returns
    -------
    Instruction
        A instrução.
    """
    quadrant = word & 3
    if quadrant == 3:
        return _wide(address, word & 0xFFFFFFFF)
    base = Instruction(address, word & 0xFFFF, 2)
    if quadrant == 1:
        return _quadrant_one(base, xlen)
    if quadrant == 2:
        return _quadrant_two(base)
    return base
