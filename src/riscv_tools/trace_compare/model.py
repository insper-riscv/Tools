"""The records both sides of a trace comparison are reduced to."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MemAccess:
    """One data memory access of an instruction.

    Attributes
    ----------
    write : bool
        True for a store, False for a load.
    address : int
        Byte address of the access.
    size : int
        Bytes accessed (1, 2, 4 or 8).
    value : int or None
        What a store writes. None for a load, whose value is the one
        written to the destination register.
    """

    write: bool
    address: int
    size: int
    value: int | None = None
    also: tuple[MemAccess, ...] = ()


@dataclass(frozen=True)
class Retired:
    """One retired instruction.

    Attributes
    ----------
    index : int
        Position in its own trace, from 0.
    pc : int
        Address of the instruction.
    insn : int
        Encoding; a compressed instruction keeps its 16 bits.
    rd : int or None
        Destination register, None when it writes none (x0 included).
    rd_value : int or None
        Value written to rd.
    mem : MemAccess or None
        The data access, when there is one.
    event : str
        "" for a plain instruction, "trap" for one that trapped and
        "intr" for the first one of an interrupt handler.
    """

    index: int
    pc: int
    insn: int
    rd: int | None = None
    rd_value: int | None = None
    mem: MemAccess | None = None
    event: str = ""


@dataclass(frozen=True)
class Divergence:
    """The first point where the two traces differ.

    Attributes
    ----------
    index : int
        Position of the instruction in the reference trace.
    field : str
        What differs: pc, insn, rd, rd_value, mem, mem_value or length.
    spike : Retired or None
        The reference record, None when the reference ended first.
    hw : Retired or None
        The record of the design, None when it ended first.
    note : str
        What the person needs to read the difference, such as the
        masked value the instruction depends on.
    """

    index: int
    field: str
    spike: Retired | None
    hw: Retired | None
    note: str = ""


_LENGTH_BITS = 0b11


def is_compressed(insn: int) -> bool:
    """Tell whether an encoding is a 16-bit instruction.

    Parameters
    ----------
    insn : int
        The encoding; only its low two bits are read.

    Returns
    -------
    bool
        True when the low two bits aren't both set.
    """
    return insn & _LENGTH_BITS != _LENGTH_BITS
