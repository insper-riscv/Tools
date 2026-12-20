"""Lê o trace de aposentadoria do design (JSON Lines).

Um objeto por instrução aposentada, na ordem de aposentadoria. Os
números são inteiros ou strings `"0x..."`; campo ausente quer dizer
"nenhum":

    {"pc": "0x0", "insn": "0x000012b7", "rd": 5, "rd_value": "0x1000"}
    {"pc": "0x8", "insn": "0x0062a023",
     "mem": {"op": "w", "addr": "0x1000", "size": 4, "value": "0x2a"}}

`rd` 0 quer dizer que não há escrita. `event` é "trap" ou "intr" (veja
Retired). Uma linha com `event` e sem `pc` nem `insn` não aposenta nada,
como as linhas de contexto e de trap do `trace decode`, e é pulada.
"""

import json
from pathlib import Path
from typing import Any, cast

from riscv_tools.trace_compare.model import MemAccess, Retired


class TraceFormatError(ValueError):
    """O arquivo de trace não segue o formato."""


def _number(value: Any, what: str, line: int) -> int:
    """Transforma um inteiro ou uma string `0x` em int.

    Parameters
    ----------
    value : Any
        O que o arquivo guarda.
    what : str
        O nome do campo, para o erro.
    line : int
        A linha do arquivo, para o erro.

    Returns
    -------
    int
        O número.

    Raises
    ------
    TraceFormatError
        O valor não é um número.
    """
    try:
        if isinstance(value, bool):
            raise ValueError(what)
        return int(value, 0) if isinstance(value, str) else int(value)
    except (TypeError, ValueError) as err:
        raise TraceFormatError(f"line {line}: bad {what}: {value!r}") from err


def _mem(value_of_line: Any, line: int) -> MemAccess | None:
    """Lê o objeto `mem` de uma linha.

    Parameters
    ----------
    value_of_line : Any
        O valor JSON de `mem`, None quando a instrução não acessa dados.
    line : int
        A linha do arquivo, para o erro.

    Returns
    -------
    MemAccess or None
        O acesso.

    Raises
    ------
    TraceFormatError
        `mem` não é um objeto, ou o `op` dele não é "r" nem "w".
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
    """Lê uma linha do trace.

    Parameters
    ----------
    raw : dict
        O objeto JSON da linha.
    number : int
        A linha do arquivo, para o erro.
    index : int
        Posição do registro no trace.

    Returns
    -------
    Retired
        A instrução.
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
    """Distingue uma linha de evento de uma instrução aposentada.

    Parameters
    ----------
    raw : Any
        O valor JSON da linha.

    Returns
    -------
    bool
        True para um objeto com `event` e sem `pc` nem `insn`.
    """
    if not isinstance(raw, dict):
        return False
    keys = cast("dict[str, Any]", raw).keys()
    return "event" in keys and not {"pc", "insn"} & set(keys)


def parse_hw_trace(path: Path) -> list[Retired]:
    """Lê um trace de aposentadoria do design.

    Parameters
    ----------
    path : Path
        O arquivo JSON Lines.

    Returns
    -------
    list of Retired
        As instruções na ordem de aposentadoria.

    Raises
    ------
    TraceFormatError
        Uma linha não é um objeto JSON com `pc` e `insn`.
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
