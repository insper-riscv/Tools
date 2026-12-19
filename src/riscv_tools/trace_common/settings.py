"""As chaves `DBG_TRACE_*` de um `platform.yaml`.

Elas ficam em `core.parameters`, com o nome da constante do
`config_pkg`. Os valores aceitos e o padrão de cada uma vêm da tabela
de extensões, assim como as dependências entre elas, conferidas quando
o arquivo da plataforma é lido.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple, cast

import yaml

from riscv_tools.extensions import TABLE
from riscv_tools.extensions.combine import closure
from riscv_tools.extensions.parameters import BOOLEAN, check_values
from riscv_tools.extensions.trace import (
    TRACE_PARAMETERS,
    TRACE_PREFIX,
    trace_problem,
)

_ROWS = {p.name: p for p in TRACE_PARAMETERS}
FORMATS = _ROWS["DBG_TRACE_FORMAT"].values


def _on(name: str) -> bool:
    """Dá o padrão de uma constante booleana."""
    return _ROWS[name].default == "true"


def _text(name: str) -> str:
    """Dá o padrão de uma constante enumerada."""
    return _ROWS[name].default


def _count(name: str) -> int:
    """Dá o padrão de uma constante numérica."""
    return int(_ROWS[name].default)


class TraceSettings(NamedTuple):
    """O trace que o hardware de uma plataforma tem.

    Parameters
    ----------
    enabled : bool
        `DBG_TRACE`.
    protocol : str
        `DBG_TRACE_FORMAT`.
    data : bool
        `DBG_TRACE_DATA`.
    ntrace_mode : str
        `DBG_TRACE_NTRACE_MODE`.
    sink : str
        `DBG_TRACE_SINK`.
    ram_kb : int
        `DBG_TRACE_RAM_KB`.
    pib_width : int
        `DBG_TRACE_PIB_WIDTH`.
    connector : str
        `DBG_TRACE_CONNECTOR`.
    return_mode : str
        `DBG_TRACE_RETURN_MODE`.
    return_stack : int
        `DBG_TRACE_RETURN_STACK`.
    bpred_bits : int
        `DBG_TRACE_BPRED_BITS`.
    jtc_bits : int
        `DBG_TRACE_JTC_BITS`.
    time_bits : int
        `DBG_TRACE_TIME_BITS`.
    context_bits : int
        `DBG_TRACE_CONTEXT_BITS`.
    compressed : bool
        `ISA_ZCA`, lida de `core.extensions`; não é uma constante
        `DBG_TRACE*`. Sem plataforma, verdadeiro.
    """

    enabled: bool = _on("DBG_TRACE")
    protocol: str = _text("DBG_TRACE_FORMAT")
    data: bool = _on("DBG_TRACE_DATA")
    ntrace_mode: str = _text("DBG_TRACE_NTRACE_MODE")
    sink: str = _text("DBG_TRACE_SINK")
    ram_kb: int = _count("DBG_TRACE_RAM_KB")
    pib_width: int = _count("DBG_TRACE_PIB_WIDTH")
    connector: str = _text("DBG_TRACE_CONNECTOR")
    return_mode: str = _text("DBG_TRACE_RETURN_MODE")
    return_stack: int = _count("DBG_TRACE_RETURN_STACK")
    bpred_bits: int = _count("DBG_TRACE_BPRED_BITS")
    jtc_bits: int = _count("DBG_TRACE_JTC_BITS")
    time_bits: int = _count("DBG_TRACE_TIME_BITS")
    context_bits: int = _count("DBG_TRACE_CONTEXT_BITS")
    compressed: bool = True


def _value(name: str, value: object) -> object:
    """Confere o valor de uma constante como a leitura da plataforma."""
    row = _ROWS[name]
    text = str(value)
    bad = check_values((row,), (), {name: text})
    if bad:
        raise ValueError(f"{bad}, not {value!r}")
    if row.type == BOOLEAN:
        return text.lower() == "true"
    return text if row.type else int(text)


def constant_name(field: str) -> str:
    """Dá a constante do `config_pkg` de um campo.

    Parameters
    ----------
    field : str
        O campo de `TraceSettings`.

    Returns
    -------
    str
        O nome, como `DBG_TRACE_SINK`.
    """
    special = {"enabled": "DBG_TRACE", "protocol": "DBG_TRACE_FORMAT"}
    return special.get(field, f"DBG_TRACE_{field.upper()}")


def settings_from(parameters: Mapping[str, Any]) -> TraceSettings:
    """Monta as configurações a partir de `core.parameters`.

    Parameters
    ----------
    parameters : mapping
        Constantes e valores; as de outras famílias são ignoradas.

    Returns
    -------
    TraceSettings
        As configurações, com o padrão no que falta.

    Raises
    ------
    ValueError
        Uma constante `DBG_TRACE*` desconhecida, com valor inválido ou
        ainda recusado.
    """
    fields = {
        constant_name(f): f for f in TraceSettings._fields if f != "compressed"
    }
    found: dict[str, Any] = {}
    for name, value in parameters.items():
        if not name.startswith(TRACE_PREFIX):
            continue
        if name not in fields:
            raise ValueError(f"unknown trace parameter {name}")
        found[fields[name]] = _value(name, value)
    return TraceSettings(**found)


def _mapping(value: object) -> dict[str, Any]:
    """Dá o mapa, ou um vazio quando o valor não é um."""
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _compressed(core: Mapping[str, Any]) -> bool:
    """Diz se `core.extensions` liga a `Zca`, direta ou implicada."""
    written = cast("list[Any]", core.get("extensions") or [])
    listed = {str(item).lower() for item in written}
    names = [e.name for e in TABLE.ranked() if e.name.lower() in listed]
    return "Zca" in closure(names)


def load_settings(platform_file: Path) -> TraceSettings:
    """Lê as configurações de trace de um `platform.yaml`.

    Parameters
    ----------
    platform_file : Path
        O arquivo da plataforma.

    Returns
    -------
    TraceSettings
        As configurações.

    Raises
    ------
    ValueError
        Uma constante desconhecida, com valor inválido ou que quebra uma
        regra entre os parâmetros do trace.
    """
    text = platform_file.read_text(encoding="utf-8")
    platform = _mapping(yaml.safe_load(text))
    core = _mapping(platform.get("core"))
    parameters = _mapping(core.get("parameters"))
    found = settings_from(parameters)
    written = {
        name: str(value)
        for name, value in parameters.items()
        if name.startswith(TRACE_PREFIX)
    }
    bad = trace_problem(written, str(platform.get("target") or ""))
    if bad:
        raise ValueError(f"core.parameters: {bad}")
    return found._replace(compressed=_compressed(core))
