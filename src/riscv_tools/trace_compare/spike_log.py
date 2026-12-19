"""Read the commit log of Spike (`-l --log-commits`).

A commit line has the form

    core   0: 3 0x00000000 (0x000012b7) x5  0x00001000

with the privilege level, the pc, the encoding and then what the
instruction wrote: a register (`x5`), a memory access (`mem 0xADDR
[0xVALUE]`) and CSRs (`c832_mscratch 0x...`). The disassembly lines
that Spike prints next to them are left out.
"""

import re
from dataclasses import replace
from pathlib import Path

from riscv_tools.trace_compare.model import (
    MemAccess,
    Retired,
    is_compressed,
)

_COMMIT = re.compile(
    r"^core\s+(?P<hart>\d+):\s+\d+\s+0x(?P<pc>[0-9a-f]+)\s+"
    r"\(0x(?P<insn>[0-9a-f]+)\)(?P<rest>.*)$"
)
_REG = re.compile(r"^x(\d+)$")
_LOAD_OPCODE, _AMO_OPCODE = 0x03, 0x2F
_DOUBLE = 3
_RV32 = 32
_LOAD_SIZE = {0: 1, 4: 1, 1: 2, 5: 2, 2: 4, 6: 4, 3: 8}
# Cargas de 16 bits, por (quadrante, funct3). As de funct3 3 leem 8
# bytes em RV64 e são as `c.flw` de 4 bytes em RV32.
_COMPRESSED_LOADS = {(0, 1): 8, (0, 2): 4, (2, 1): 8, (2, 2): 4}
_WIDE_LOADS = ((0, 3), (2, 3))
# Na Zcb o funct6 separa `c.lbu` das cargas de meia palavra.
_ZCB_LOADS = {0b100000: 1, 0b100001: 2}
# No Zcmp (`cm.pop`) cada acesso tem a largura do registrador.
_ZCMP = (2, 5)
_RV32_PC_DIGITS = 8


def _mem_size(insn: int, digits: int | None, xlen: int) -> int:
    """Give the bytes of a memory access.

    Parameters
    ----------
    insn : int
        The encoding of the instruction.
    digits : int or None
        The hex digits Spike prints for a stored value, None for a
        load.
    xlen : int
        The width of the registers, 32 or 64.

    Returns
    -------
    int
        The size of the access; a store has the one of its value, a
        load the one of its encoding.
    """
    if digits is not None:
        return max(digits // 2, 1)
    if is_compressed(insn):
        return _compressed_size(insn, xlen)
    if insn & 0x7F == _LOAD_OPCODE:
        return _LOAD_SIZE.get((insn >> 12) & 7, 4)
    if insn & 0x7F == _AMO_OPCODE:
        return 8 if (insn >> 12) & 7 == _DOUBLE else 4
    return 4


def _compressed_size(insn: int, xlen: int) -> int:
    """Give the bytes of a load of a 16-bit instruction."""
    form = (insn & 0x3, (insn >> 13) & 7)
    if form == (0, 4):
        return _ZCB_LOADS.get(insn >> 10, 4)
    if form in _WIDE_LOADS:
        return 8 if xlen > _RV32 else 4
    if form == _ZCMP:
        return xlen // 8
    return _COMPRESSED_LOADS.get(form, 4)


def _parse_mem(
    insn: int, tokens: list[str], pos: int, xlen: int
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
    xlen : int
        The width of the registers, 32 or 64.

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
        size=_mem_size(insn, digits, xlen),
        value=None if text is None else int(text, 16),
    )
    return access, pos + (3 if has_value else 2)


def _parse_rest(
    insn: int, tokens: list[str], xlen: int
) -> tuple[int | None, int | None, list[MemAccess]]:
    """Read what an instruction wrote from the words after its code.

    Parameters
    ----------
    insn : int
        The encoding of the instruction.
    tokens : list of str
        The words of the line after the encoding.
    xlen : int
        The width of the registers, 32 or 64.

    Returns
    -------
    tuple
        The destination register, its value and the memory accesses.
        A word without its pair at the end of the line is ignored.
    """
    rd = rd_value = None
    accesses: list[MemAccess] = []
    pos = 0
    while pos + 1 < len(tokens):
        if tokens[pos] == "mem":
            access, pos = _parse_mem(insn, tokens, pos, xlen)
            accesses.append(access)
            continue
        match = _REG.match(tokens[pos])
        if match is not None and int(match.group(1)) != 0:
            rd, rd_value = int(match.group(1)), int(tokens[pos + 1], 16)
        pos += 2
    return rd, rd_value, accesses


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
        xlen = _RV32 if len(match.group("pc")) <= _RV32_PC_DIGITS else 64
        rd, rd_value, accesses = _parse_rest(
            insn, match.group("rest").split(), xlen
        )
        # Numa AMO ou `cm.push` o projeto informa uma escrita; sem
        # escrita, uma das leituras.
        same = [a for a in accesses if a.write] or accesses
        mem = replace(same[0], also=tuple(same[1:])) if same else None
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
