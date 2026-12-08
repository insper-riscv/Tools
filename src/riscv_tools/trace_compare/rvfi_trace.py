"""Read the trace file of the Core testbench (RVFI layout).

One line by cycle that retires or traps, 21 columns separated by a
space, in lower-case hexadecimal without `0x`:

    order valid insn trap halt intr mode ixl rs1_addr rs2_addr
    rs1_rdata rs2_rdata rd_addr rd_wdata pc_rdata pc_wdata mem_addr
    mem_rmask mem_wmask mem_rdata mem_wdata

A line with `valid` is a retired instruction; a line with `trap` and
no `valid` is an instruction that took a synchronous exception, of
which only `insn` and `pc_rdata` hold. The access size is the number
of bits of the byte mask and the value is the word shifted down to
the lowest bit of the mask.
"""

from pathlib import Path

from riscv_tools.trace_compare.hw_trace import TraceFormatError
from riscv_tools.trace_compare.model import MemAccess, Retired

_COLUMNS = 21
(
    _ORDER,
    _VALID,
    _INSN,
    _TRAP,
    _HALT,
    _INTR,
    _MODE,
    _IXL,
    _RS1_ADDR,
    _RS2_ADDR,
    _RS1_RDATA,
    _RS2_RDATA,
    _RD_ADDR,
    _RD_WDATA,
    _PC_RDATA,
    _PC_WDATA,
    _MEM_ADDR,
    _MEM_RMASK,
    _MEM_WMASK,
    _MEM_RDATA,
    _MEM_WDATA,
) = range(_COLUMNS)


def _access(cols: list[int]) -> MemAccess | None:
    """Turn the memory columns of a line into an access.

    Parameters
    ----------
    cols : list of int
        The columns of the line, already read as numbers.

    Returns
    -------
    MemAccess or None
        The access, None when both byte masks are zero.
    """
    write = cols[_MEM_WMASK] != 0
    mask = cols[_MEM_WMASK] if write else cols[_MEM_RMASK]
    if mask == 0:
        return None
    low = (mask & -mask).bit_length() - 1
    size = mask.bit_count()
    word = cols[_MEM_WDATA]
    value = (word >> (8 * low)) & ((1 << (8 * size)) - 1)
    return MemAccess(
        write=write,
        address=cols[_MEM_ADDR],
        size=size,
        value=value if write else None,
    )


def _event(cols: list[int]) -> str:
    """Give the event a line marks.

    Parameters
    ----------
    cols : list of int
        The columns of the line.

    Returns
    -------
    str
        `trap` for an exception, `intr` for the first instruction of
        a handler, "" otherwise.
    """
    if cols[_TRAP] and not cols[_VALID]:
        return "trap"
    return "intr" if cols[_INTR] else ""


def _line(text: str, number: int, index: int) -> Retired:
    """Read one line of the file.

    Parameters
    ----------
    text : str
        The line.
    number : int
        The line of the file, for the error.
    index : int
        Position of the record in the trace.

    Returns
    -------
    Retired
        The instruction.

    Raises
    ------
    TraceFormatError
        The line doesn't have 21 hexadecimal columns.
    """
    words = text.split()
    if len(words) != _COLUMNS:
        raise TraceFormatError(
            f"line {number}: {len(words)} columns, expected {_COLUMNS}"
        )
    try:
        cols = [int(word, 16) for word in words]
    except ValueError as err:
        raise TraceFormatError(f"line {number}: not hexadecimal") from err
    event = _event(cols)
    retired = event != "trap"
    rd = cols[_RD_ADDR] if retired and cols[_RD_ADDR] else None
    return Retired(
        index=index,
        pc=cols[_PC_RDATA],
        insn=cols[_INSN],
        rd=rd,
        rd_value=cols[_RD_WDATA] if rd is not None else None,
        mem=_access(cols) if retired else None,
        event=event,
    )


def parse_rvfi_trace(path: Path) -> list[Retired]:
    """Read the trace file of the Core testbench.

    Parameters
    ----------
    path : Path
        The file, one line by cycle that retires or traps.

    Returns
    -------
    list of Retired
        The instructions in retirement order.

    Raises
    ------
    TraceFormatError
        A line doesn't follow the layout.
    """
    records: list[Retired] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, text in enumerate(lines, start=1):
        if text.strip():
            records.append(_line(text, number, len(records)))
    return records
