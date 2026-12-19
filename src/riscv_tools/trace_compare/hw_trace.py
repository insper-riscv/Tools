"""Read the retirement trace of the design (JSON Lines).

One object by retired instruction, in retirement order. Numbers are
integers or `"0x..."` strings; absent fields mean "none":

    {"pc": "0x0", "insn": "0x000012b7", "rd": 5, "rd_value": "0x1000"}
    {"pc": "0x8", "insn": "0x0062a023",
     "mem": {"op": "w", "addr": "0x1000", "size": 4, "value": "0x2a"}}

`rd` 0 means no write. `event` is "trap" or "intr" (see Retired).
A line with `event` and neither `pc` nor `insn` retires nothing, such as
the context and trap lines of `trace decode`, and is skipped.
"""

import json
from pathlib import Path
from typing import Any, cast

from riscv_tools.trace_compare.model import MemAccess, Retired


class TraceFormatError(ValueError):
    """The trace file doesn't follow the format."""


def _number(value: Any, what: str, line: int) -> int:
    """Convert an integer or a `0x` string to an int.

    Parameters
    ----------
    value : Any
        What the file holds.
    what : str
        The field name, for the error.
    line : int
        The line of the file, for the error.

    Returns
    -------
    int
        The number.

    Raises
    ------
    TraceFormatError
        The value isn't a number.
    """
    try:
        if isinstance(value, bool):
            raise ValueError(what)
        return int(value, 0) if isinstance(value, str) else int(value)
    except (TypeError, ValueError) as err:
        raise TraceFormatError(f"line {line}: bad {what}: {value!r}") from err


def _mem(value_of_line: Any, line: int) -> MemAccess | None:
    """Read the `mem` object of a line.

    Parameters
    ----------
    value_of_line : Any
        The JSON value of `mem`, None when the instruction has no data
        access.
    line : int
        The line of the file, for the error.

    Returns
    -------
    MemAccess or None
        The access.

    Raises
    ------
    TraceFormatError
        `mem` isn't an object, or its `op` isn't "r" or "w".
    """
    if value_of_line is None:
        return None
    if not isinstance(value_of_line, dict):
        raise TraceFormatError(f"line {line}: mem is not an object")
    raw = cast("dict[str, Any]", value_of_line)
    if raw.get("op") not in ("r", "w"):
        raise TraceFormatError(f"line {line}: bad mem.op: {raw.get('op')!r}")
    write = raw["op"] == "w"
    value = raw.get("value")
    return MemAccess(
        write=write,
        address=_number(raw.get("addr"), "mem.addr", line),
        size=_number(raw.get("size", 4), "mem.size", line),
        value=_number(value, "mem.value", line) if write else None,
    )


def _record(raw: dict[str, Any], number: int, index: int) -> Retired:
    """Read one line of the trace.

    Parameters
    ----------
    raw : dict
        The JSON object of the line.
    number : int
        The line of the file, for the error.
    index : int
        Position of the record in the trace.

    Returns
    -------
    Retired
        The instruction.
    """
    rd = _number(raw.get("rd", 0), "rd", number) or None
    value = _number(raw.get("rd_value", 0), "rd_value", number) if rd else None
    return Retired(
        index=index,
        pc=_number(raw["pc"], "pc", number),
        insn=_number(raw["insn"], "insn", number),
        rd=rd,
        rd_value=value,
        mem=_mem(raw.get("mem"), number),
        event=str(raw.get("event", "")),
    )


def _retires_nothing(raw: Any) -> bool:
    """Tell an event line apart from a retired instruction.

    Parameters
    ----------
    raw : Any
        The JSON value of the line.

    Returns
    -------
    bool
        True for an object with `event` and neither `pc` nor `insn`.
    """
    if not isinstance(raw, dict):
        return False
    keys = cast("dict[str, Any]", raw).keys()
    return "event" in keys and not {"pc", "insn"} & set(keys)


def parse_hw_trace(path: Path) -> list[Retired]:
    """Read a retirement trace of the design.

    Parameters
    ----------
    path : Path
        The JSON Lines file.

    Returns
    -------
    list of Retired
        The instructions in retirement order.

    Raises
    ------
    TraceFormatError
        A line isn't a JSON object with `pc` and `insn`.
    """
    records: list[Retired] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, text in enumerate(lines, start=1):
        if not text.strip():
            continue
        try:
            raw: Any = json.loads(text)
        except json.JSONDecodeError as err:
            raise TraceFormatError(f"line {number}: {err.msg}") from err
        if _retires_nothing(raw):
            continue
        if not isinstance(raw, dict) or "pc" not in raw or "insn" not in raw:
            raise TraceFormatError(f"line {number}: needs pc and insn")
        records.append(
            _record(cast("dict[str, Any]", raw), number, len(records))
        )
    return records
