"""Read the commit log of Spike (`-l --log-commits`).

A commit line has the form

    core   0: 3 0x00000000 (0x000012b7) x5  0x00001000

with the privilege level, the pc, the encoding and then what the
instruction wrote: a register (`x5`), a memory access (`mem 0xADDR
[0xVALUE]`) and CSRs (`c832_mscratch 0x...`). The disassembly lines
that Spike prints next to them are left out.
"""

import re
from pathlib import Path

from riscv_tools.trace_compare.model import MemAccess, Retired

_COMMIT = re.compile(
    r"^core\s+(?P<hart>\d+):\s+\d+\s+0x(?P<pc>[0-9a-f]+)\s+"
    r"\(0x(?P<insn>[0-9a-f]+)\)(?P<rest>.*)$"
)
_REG = re.compile(r"^x(\d+)$")
_LOAD_OPCODE, _STORE_OPCODE = 0x03, 0x23
_LOAD_SIZE = {0: 1, 4: 1, 1: 2, 5: 2, 2: 4}


def _mem_size(insn: int, digits: int | None) -> int:
    """Give the bytes of a memory access.

    Parameters
    ----------
    insn : int
        The encoding of the instruction.
    digits : int or None
        The hex digits Spike prints for a stored value, None for a
        load.

    Returns
    -------
    int
        The size of the access; a store has the one of its value, a
        load the one of its `funct3`.
    """
    if digits is not None:
        return max(digits // 2, 1)
    if insn & 0x7F == _LOAD_OPCODE:
        return _LOAD_SIZE.get((insn >> 12) & 7, 4)
    return 4


def _parse_mem(
    insn: int, tokens: list[str], pos: int
) -> tuple[MemAccess, int]:
    """Read the memory access that starts at a `mem` word.

    Parameters
    ----------
    insn : int
        The encoding of the instruction.
    tokens : list of str
        The words of the line after the encoding.
    pos : int
        Where the `mem` word is.

    Returns
    -------
    tuple
        The access and the position of the word after it.
    """
    address = int(tokens[pos + 1], 16)
    has_value = pos + 2 < len(tokens) and tokens[pos + 2].startswith("0x")
    text = tokens[pos + 2] if has_value else None
    digits = None if text is None else len(text) - 2
    access = MemAccess(
        write=text is not None,
        address=address,
        size=_mem_size(insn, digits),
        value=None if text is None else int(text, 16),
    )
    return access, pos + (3 if has_value else 2)


def _parse_rest(
    insn: int, tokens: list[str]
) -> tuple[int | None, int | None, MemAccess | None]:
    """Read what an instruction wrote from the words after its code.

    Parameters
    ----------
    insn : int
        The encoding of the instruction.
    tokens : list of str
        The words of the line after the encoding.

    Returns
    -------
    tuple
        The destination register, its value and the memory access.
    """
    rd = rd_value = None
    mem = None
    pos = 0
    while pos < len(tokens):
        if tokens[pos] == "mem":
            mem, pos = _parse_mem(insn, tokens, pos)
            continue
        match = _REG.match(tokens[pos])
        if match is not None and int(match.group(1)) != 0:
            rd, rd_value = int(match.group(1)), int(tokens[pos + 1], 16)
        pos += 2
    return rd, rd_value, mem


def parse_spike_log(path: Path, hart: int = 0) -> list[Retired]:
    """Read the instructions that a Spike hart committed.

    Parameters
    ----------
    path : Path
        The log written with `-l --log=<path> --log-commits`.
    hart : int, optional
        The hart to read.

    Returns
    -------
    list of Retired
        The instructions in commit order.
    """
    records: list[Retired] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _COMMIT.match(line)
        if match is None or int(match.group("hart")) != hart:
            continue
        insn = int(match.group("insn"), 16)
        rd, rd_value, mem = _parse_rest(insn, match.group("rest").split())
        records.append(
            Retired(
                len(records),
                int(match.group("pc"), 16),
                insn,
                rd,
                rd_value,
                mem,
            )
        )
    return records
