"""As chaves `DBG_TRACE_*` de um `platform.yaml`.

Elas ficam em `core.parameters`, com o nome da constante do
`config_pkg`. Este módulo confere só o tipo e a faixa de cada valor; as
dependências entre constantes são do contrato de parâmetros.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple, cast

import yaml

FORMATS = ("ETRACE", "NTRACE")
NTRACE_MODES = ("BTM", "HTM", "BOTH")
SINKS = ("RAM", "SMEM", "PIB", "ATB")
CONNECTORS = ("NONE", "MIPI20", "MICTOR38")
RETURN_MODES = ("NONE", "COUNTER", "PARTIAL", "FULL")
PIB_WIDTHS = (0, 1, 2, 4, 8, 16)
TIME_BITS = (0, 16, 32, 48)
MAX_EXPONENT = 7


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
    """

    enabled: bool = False
    protocol: str = "ETRACE"
    data: bool = False
    ntrace_mode: str = "BOTH"
    sink: str = "RAM"
    ram_kb: int = 0
    pib_width: int = 0
    connector: str = "NONE"
    return_mode: str = "NONE"
    return_stack: int = 0
    bpred_bits: int = 0
    jtc_bits: int = 0
    time_bits: int = 0


def _flag(name: str, value: object) -> bool:
    """Lê um booleano."""
    text = str(value).upper()
    if text not in ("TRUE", "FALSE"):
        raise ValueError(f"{name} must be true or false, not {value!r}")
    return text == "TRUE"


def _choice(name: str, value: object, choices: tuple[str, ...]) -> str:
    """Lê um valor de uma lista de nomes."""
    text = str(value).upper()
    if text not in choices:
        listed = ", ".join(choices)
        raise ValueError(f"{name} must be one of {listed}, not {value!r}")
    return text


def _number(name: str, value: object, valid: bool) -> int:
    """Lê um inteiro que passa na conferência dada."""
    if not isinstance(value, int) or isinstance(value, bool) or not valid:
        raise ValueError(f"{name} has the invalid value {value!r}")
    return value


def _value(name: str, default: object, value: object) -> object:
    """Confere o valor de uma constante conforme o campo."""
    names = {
        "DBG_TRACE_FORMAT": FORMATS,
        "DBG_TRACE_NTRACE_MODE": NTRACE_MODES,
        "DBG_TRACE_SINK": SINKS,
        "DBG_TRACE_CONNECTOR": CONNECTORS,
        "DBG_TRACE_RETURN_MODE": RETURN_MODES,
    }
    if name in names:
        return _choice(name, value, names[name])
    if isinstance(default, bool):
        return _flag(name, value)
    number = value if isinstance(value, int) else -1
    lists = {
        "DBG_TRACE_PIB_WIDTH": PIB_WIDTHS,
        "DBG_TRACE_TIME_BITS": TIME_BITS,
    }
    if name in lists:
        return _number(name, value, number in lists[name])
    if name == "DBG_TRACE_RAM_KB":
        return _number(name, value, number >= 0 and not number & (number - 1))
    return _number(name, value, 0 <= number <= MAX_EXPONENT)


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
        Uma constante `DBG_TRACE*` desconhecida ou com valor inválido.
    """
    defaults = TraceSettings()._asdict()
    fields = {constant_name(field): field for field in defaults}
    found: dict[str, Any] = {}
    for name, value in parameters.items():
        if not name.startswith("DBG_TRACE"):
            continue
        if name not in fields:
            raise ValueError(f"unknown trace parameter {name}")
        field = fields[name]
        found[field] = _value(name, defaults[field], value)
    return TraceSettings(**found)


def _mapping(value: object) -> dict[str, Any]:
    """Dá o mapa, ou um vazio quando o valor não é um."""
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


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
        Uma constante desconhecida ou com valor inválido.
    """
    text = platform_file.read_text(encoding="utf-8")
    core = _mapping(_mapping(yaml.safe_load(text)).get("core"))
    return settings_from(_mapping(core.get("parameters")))
