"""Print the outcome of a comparison."""

import json

from riscv_tools.trace_compare.compare import CompareResult
from riscv_tools.trace_compare.model import MemAccess, Retired


def _hex(value: int | None) -> str:
    """Format a value, `-` for none."""
    return "-" if value is None else f"{value:#010x}"


def _mem_text(mem: MemAccess | None) -> str:
    """Describe a data access in one phrase."""
    if mem is None:
        return "no access"
    kind = "store" if mem.write else "load"
    value = "" if mem.value is None else f" value {_hex(mem.value)}"
    return f"{kind} {mem.size}B at {_hex(mem.address)}{value}"


def _side(name: str, record: Retired | None, field: str) -> str:
    """Describe what one side holds in the field that differs.

    Parameters
    ----------
    name : str
        `spike` or `hw`.
    record : Retired or None
        The record of that side.
    field : str
        The field that differs.

    Returns
    -------
    str
        One line.
    """
    if record is None:
        return f"  {name:<5} (no record)"
    shown = {
        "pc": _hex(record.pc),
        "insn": _hex(record.insn),
        "rd": "none" if record.rd is None else f"x{record.rd}",
        "rd_value": f"x{record.rd} = {_hex(record.rd_value)}",
    }.get(field, _mem_text(record.mem))
    where = f"pc {_hex(record.pc)}, insn {_hex(record.insn)}"
    return f"  {name:<5} {shown}  ({where})"


def as_text(result: CompareResult) -> str:
    """Write the report for a person.

    Parameters
    ----------
    result : CompareResult
        The outcome.

    Returns
    -------
    str
        The lines of the report.
    """
    lines: list[str] = []
    div = result.divergence
    if div is None:
        lines.append(f"traces agree: {result.matched} instructions")
    else:
        lines.append(
            f"first divergence at instruction {div.index} "
            f"({result.matched} matched), field {div.field}"
        )
        lines.append(_side("spike", div.spike, div.field))
        lines.append(_side("hw", div.hw, div.field))
        if div.note:
            lines.append(f"  note: {div.note}")
    if result.masked:
        left = ", ".join(f"{k} {v}" for k, v in sorted(result.masked.items()))
        lines.append(f"left out of the comparison: {left}")
    if result.hw_extra:
        lines.append(f"design retired {result.hw_extra} after the reference")
    return "\n".join(lines)


def _record(record: Retired | None) -> dict[str, object] | None:
    """Turn a record into plain data for JSON."""
    if record is None:
        return None
    mem = record.mem
    return {
        "index": record.index,
        "pc": record.pc,
        "insn": record.insn,
        "rd": record.rd,
        "rd_value": record.rd_value,
        "mem": None
        if mem is None
        else {
            "op": "w" if mem.write else "r",
            "addr": mem.address,
            "size": mem.size,
            "value": mem.value,
        },
    }


def as_json(result: CompareResult) -> str:
    """Write the report for a program.

    Parameters
    ----------
    result : CompareResult
        The outcome.

    Returns
    -------
    str
        A JSON object with `agree`, `matched`, `masked`, `hw_extra`
        and, on a difference, `divergence`.
    """
    div = result.divergence
    body: dict[str, object] = {
        "agree": div is None,
        "matched": result.matched,
        "masked": result.masked,
        "hw_extra": result.hw_extra,
    }
    if div is not None:
        body["divergence"] = {
            "index": div.index,
            "field": div.field,
            "note": div.note,
            "spike": _record(div.spike),
            "hw": _record(div.hw),
        }
    return json.dumps(body, indent=2)
