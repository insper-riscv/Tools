"""Imprime o resultado de uma comparação."""

import json

from riscv_tools.trace_compare.compare import CompareResult
from riscv_tools.trace_compare.model import MemAccess, Retired


def _hex(value: int | None) -> str:
    """Formata um valor, `-` para nenhum."""
    return "-" if value is None else f"{value:#010x}"


def _mem_text(mem: MemAccess | None) -> str:
    """Descreve um acesso a dados numa frase."""
    if mem is None:
        return "no access"
    kind = "store" if mem.write else "load"
    value = "" if mem.value is None else f" value {_hex(mem.value)}"
    return f"{kind} {mem.size}B at {_hex(mem.address)}{value}"


def _side(name: str, record: Retired | None, field: str) -> str:
    """Descreve o que um lado tem no campo que difere.

    Parameters
    ----------
    name : str
        `spike` ou `hw`.
    record : Retired or None
        O registro daquele lado.
    field : str
        O campo que difere.

    Returns
    -------
    str
        Uma linha.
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
    """Escreve o relatório para uma pessoa.

    Parameters
    ----------
    result : CompareResult
        O resultado.

    Returns
    -------
    str
        As linhas do relatório.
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
    """Transforma um registro em dados simples para JSON."""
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
    """Escreve o relatório para um programa.

    Parameters
    ----------
    result : CompareResult
        O resultado.

    Returns
    -------
    str
        Um objeto JSON com `agree`, `matched`, `masked`, `hw_extra` e,
        havendo diferença, `divergence`.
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
