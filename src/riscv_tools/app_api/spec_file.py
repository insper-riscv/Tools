"""Lê o documento JSON que `new-project --spec` recebe."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.app_api.envelope import SCHEMA_VERSION, ApiError
from riscv_tools.new_project import (
    ProjectSpec,
    check_title,
    parse_size,
    slugify,
)

_REQUIRED = ("schema_version", "name", "target")
_OPTIONAL = (
    "board",
    "software",
    "console",
    "profile",
    "instr",
    "data",
    "icache_bits",
    "dcache_bits",
    "peripherals",
    "generate",
)


@dataclass(frozen=True)
class SpecFile:
    """O que um documento de especificação pede.

    Parameters
    ----------
    spec : ProjectSpec
        As escolhas do projeto.
    generate : bool
        Se gera os arquivos que decorrem da plataforma.
    """

    spec: ProjectSpec
    generate: bool


def read_request(text: str) -> dict[str, Any]:
    """Lê um pedido JSON e confere o `schema_version` dele.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    dict of {str: Any}
        Os campos.

    Raises
    ------
    ApiError
        `invalid_request` para um texto que não é um objeto JSON e
        `unsupported_schema` para outra versão.
    """
    try:
        found = json.loads(text)
    except json.JSONDecodeError as error:
        raise ApiError("invalid_request", f"not JSON: {error}") from error
    if not isinstance(found, dict):
        raise ApiError("invalid_request", "the request is not a JSON object")
    fields = cast("dict[str, Any]", found)
    if fields.get("schema_version") != SCHEMA_VERSION:
        raise ApiError(
            "unsupported_schema",
            f"schema_version must be {SCHEMA_VERSION}",
        )
    return fields


def _typed(
    fields: dict[str, Any], key: str, kind: type, default: Any = None
) -> Any:
    """Lê um campo opcional com o tipo dele. Null assume o padrão."""
    value = fields.get(key)
    if value is None:
        return default
    flag = kind is int and isinstance(value, bool)
    if not isinstance(value, kind) or flag:
        raise ApiError("invalid_spec", f"{key} must be a {kind.__name__}")
    return value


def _size(
    fields: dict[str, Any], key: str, parse: Callable[[str], int]
) -> int | None:
    """Lê um tamanho opcional, número ou texto como `64K`."""
    value = fields.get(key)
    return None if value is None else parse(str(value))


def _names(fields: dict[str, Any]) -> tuple[str, ...]:
    """Lê a lista de periféricos."""
    listed: list[Any] = _typed(fields, "peripherals", list, [])
    names = tuple(str(name).lower() for name in listed)
    if len(set(names)) != len(names):
        raise ApiError("invalid_spec", "a peripheral is listed twice")
    return names


def _check_keys(fields: dict[str, Any]) -> None:
    """Recusa um campo desconhecido ou ausente."""
    unknown = sorted(set(fields) - set(_REQUIRED) - set(_OPTIONAL))
    if unknown:
        raise ApiError("invalid_spec", f"unknown fields: {unknown}")
    missing = [key for key in _REQUIRED if fields.get(key) is None]
    if missing:
        raise ApiError("invalid_spec", f"missing fields: {missing}")


def read_spec(text: str) -> SpecFile:
    """Lê o documento de `new-project --spec`.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    SpecFile
        As escolhas.

    Raises
    ------
    ApiError
        Se o documento não segue o contrato.
    """
    fields = read_request(text)
    _check_keys(fields)
    try:
        title = check_title(str(fields["name"]))
        spec = ProjectSpec(
            name=slugify(title),
            title=title,
            board=_typed(fields, "board", str, ""),
            target=_typed(fields, "target", str),
            software=_typed(fields, "software", bool, default=True),
            console=_typed(fields, "console", str),
            profile=_typed(fields, "profile", str),
            instr_bytes=_size(fields, "instr", parse_size),
            data_bytes=_size(fields, "data", parse_size),
            icache_bits=_typed(fields, "icache_bits", int),
            dcache_bits=_typed(fields, "dcache_bits", int),
            peripherals=_names(fields),
        )
    except ValueError as error:
        raise ApiError("invalid_spec", str(error)) from error
    return SpecFile(spec, _typed(fields, "generate", bool, default=True))
