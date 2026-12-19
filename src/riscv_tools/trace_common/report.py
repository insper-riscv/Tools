"""Escreve o que o decodificador reconstruiu."""

import json
from collections.abc import Iterable, Mapping

from riscv_tools.trace_common.events import (
    Context,
    DataAccess,
    Event,
    Lost,
    Retired,
    Trap,
)
from riscv_tools.trace_common.lines import Location
from riscv_tools.trace_common.program import Program


def _hex(value: int | None) -> str:
    """Escreve um número opcional em hexadecimal."""
    return "-" if value is None else f"{value:#x}"


def _describe(event: Trap | Lost | Context | DataAccess) -> str:
    """Descreve numa linha o que não é uma instrução."""
    if isinstance(event, Trap):
        names = {True: "interrupt", False: "exception", None: "trap"}
        cause = "-" if event.cause is None else event.cause
        return (
            f"-- {names[event.interrupt]} cause={cause} "
            f"value={event.value:#x} "
            f"epc={_hex(event.epc)}"
        )
    if isinstance(event, Lost):
        return f"-- trace lost: {event.reason}"
    if isinstance(event, Context):
        stamp = "" if event.time is None else f" time={event.time}"
        return (
            f"-- privilege={event.privilege} context={event.context}{stamp}"
        )
    return (
        f"-- {event.operation} address={_hex(event.address)} "
        f"value={_hex(event.value)} size={event.size}"
    )


def as_text(
    events: Iterable[Event], locations: Mapping[int, Location]
) -> list[str]:
    """Escreve os eventos, um por linha.

    Parameters
    ----------
    events : iterable of Event
        O que o decodificador reconstruiu.
    locations : mapping of int to Location
        O ponto do código-fonte de cada endereço.

    Returns
    -------
    list of str
        As linhas.
    """
    rows: list[str] = []
    for event in events:
        if isinstance(event, Retired):
            where = locations.get(event.pc, Location())
            rows.append(
                f"{event.pc:#010x}  {where.file}:{where.line}  "
                f"{where.function}"
            )
        else:
            rows.append(_describe(event))
    return rows


def as_json(
    events: Iterable[Event],
    locations: Mapping[int, Location],
    program: Program,
) -> list[str]:
    """Escreve os eventos em JSON Lines.

    As instruções saem no formato que o `trace-compare` lê.

    Parameters
    ----------
    events : iterable of Event
        O que o decodificador reconstruiu.
    locations : mapping of int to Location
        O ponto do código-fonte de cada endereço.
    program : Program
        O programa, de onde sai a codificação de cada instrução.

    Returns
    -------
    list of str
        Um objeto JSON por linha.
    """
    rows: list[str] = []
    for event in events:
        if isinstance(event, Retired):
            where = locations.get(event.pc, Location())
            record: dict[str, object] = {
                "pc": event.pc,
                "insn": program.instruction(event.pc).word,
                **where._asdict(),
            }
        else:
            name = type(event).__name__.lower()
            record = {"event": name, **event._asdict()}
        rows.append(json.dumps(record))
    return rows
