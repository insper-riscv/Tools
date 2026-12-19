"""What a comparison may leave out, and what depends on it.

Some values differ between Spike and the design without a defect: the
timer, the counters, a peripheral that Spike doesn't have. The person
names them, the comparison skips the value and reports how many it
skipped. Whatever is computed from a skipped value is skipped too
(taint), so one masked read doesn't show up later as a false defect.
"""

from dataclasses import dataclass

from riscv_tools.trace_compare.model import Retired, is_compressed

CSR_NAMES = {
    "cycle": 0xC00,
    "time": 0xC01,
    "instret": 0xC02,
    "cycleh": 0xC80,
    "timeh": 0xC81,
    "instreth": 0xC82,
    "mcycle": 0xB00,
    "minstret": 0xB02,
    "mcycleh": 0xB80,
    "minstreth": 0xB82,
    "mip": 0x344,
}
MRET = 0x30200073
_OP, _OP_IMM, _LOAD, _STORE = 0x33, 0x13, 0x03, 0x23
_BRANCH, _JALR, _SYSTEM, _AMO = 0x63, 0x67, 0x73, 0x2F
# As instruções de palavra do RV64 (`addw`, `addiw` e as outras).
_OP_32, _OP_IMM_32 = 0x3B, 0x1B
_CSR_REG_FORMS = (1, 2, 3)
_CSR_IMM_FORMS = (5, 6, 7)


@dataclass(frozen=True)
class Masks:
    """The values a comparison doesn't compare.

    Attributes
    ----------
    csrs : frozenset of int
        CSR numbers whose reads aren't compared.
    mmio : tuple of (int, int)
        (base, size) of the ranges whose loads aren't compared; Spike
        must have them as memory, or it traps on the access.
    interrupts : bool
        Skip each interrupt handler of the design, from the record
        marked "intr" up to its `mret`.
    """

    csrs: frozenset[int] = frozenset()
    mmio: tuple[tuple[int, int], ...] = ()
    interrupts: bool = False


def parse_csrs(text: str) -> frozenset[int]:
    """Read a comma-separated list of CSR names or numbers.

    Parameters
    ----------
    text : str
        For example `time,mip,0x7c0`.

    Returns
    -------
    frozenset of int
        The CSR numbers.

    Raises
    ------
    ValueError
        A word is neither a known name nor a number.
    """
    found: set[int] = set()
    for word in filter(None, (w.strip() for w in text.split(","))):
        found.add(CSR_NAMES[word] if word in CSR_NAMES else int(word, 0))
    return frozenset(found)


def parse_range(text: str) -> tuple[int, int]:
    """Read a `BASE:SIZE` range.

    Parameters
    ----------
    text : str
        For example `0x10000000:0x1000`.

    Returns
    -------
    tuple of int
        The base and the size.

    Raises
    ------
    ValueError
        The text isn't two numbers separated by a colon.
    """
    base, size = text.split(":")
    return int(base, 0), int(size, 0)


def csr_read(record: Retired) -> int | None:
    """Give the CSR a record reads into its destination register.

    Parameters
    ----------
    record : Retired
        The instruction.

    Returns
    -------
    int or None
        The CSR number, None for a record that isn't a CSR access that
        writes a register.
    """
    funct3 = (record.insn >> 12) & 7
    is_csr = record.insn & 0x7F == _SYSTEM and funct3 in (
        *_CSR_REG_FORMS,
        *_CSR_IMM_FORMS,
    )
    if not is_csr or record.rd is None or is_compressed(record.insn):
        return None
    return record.insn >> 20


def in_ranges(address: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    """Tell whether an address is inside one of the ranges.

    Parameters
    ----------
    address : int
        The byte address.
    ranges : tuple of (int, int)
        The (base, size) pairs.

    Returns
    -------
    bool
        True when it is.
    """
    return any(base <= address < base + size for base, size in ranges)


def sources(insn: int) -> tuple[int, ...]:
    """Give the registers a 32-bit instruction reads.

    Parameters
    ----------
    insn : int
        The encoding.

    Returns
    -------
    tuple of int
        The source registers, x0 left out.
    """
    opcode, funct3 = insn & 0x7F, (insn >> 12) & 7
    rs1, rs2 = (insn >> 15) & 31, (insn >> 20) & 31
    csr_reg = opcode == _SYSTEM and funct3 in _CSR_REG_FORMS
    if opcode in (_OP, _OP_32, _STORE, _BRANCH, _AMO):
        regs: tuple[int, ...] = (rs1, rs2)
    elif opcode in (_OP_IMM, _OP_IMM_32, _LOAD, _JALR) or csr_reg:
        regs = (rs1,)
    else:
        regs = ()
    return tuple(reg for reg in regs if reg)


def is_branch(insn: int) -> bool:
    """Tell whether an instruction chooses the next pc from registers.

    Parameters
    ----------
    insn : int
        The encoding.

    Returns
    -------
    bool
        True for a conditional branch and for `jalr`.
    """
    return insn & 0x7F in (_BRANCH, _JALR)
