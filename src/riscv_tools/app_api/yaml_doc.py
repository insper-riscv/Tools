"""Lê, muda e escreve uma plataforma sem perder os comentários."""

import io
import re
from dataclasses import dataclass
from typing import Any, cast

from ruamel.yaml import YAML, YAMLError
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarint import HexCapsInt, HexInt, ScalarInt

from riscv_tools.app_api.envelope import ApiError

_HEX = re.compile(r"0x([0-9A-Fa-f]+)")
_OPS = ("set", "delete", "rename")


def _yaml() -> YAML:
    """Dá o leitor e escritor com o layout de uma plataforma."""
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def load(text: str) -> CommentedMap:
    """Lê um documento que precisa ser um mapeamento.

    Parameters
    ----------
    text : str
        O arquivo.

    Returns
    -------
    CommentedMap
        O documento, com os comentários.

    Raises
    ------
    ApiError
        `invalid_platform` quando o texto não é um mapeamento YAML.
    """
    try:
        found = _yaml().load(text)
    except YAMLError as error:
        raise ApiError("invalid_platform", f"invalid YAML: {error}") from error
    if not isinstance(found, CommentedMap):
        raise ApiError("invalid_platform", "the file is not a YAML mapping")
    return found


def dump(document: CommentedMap) -> str:
    """Escreve um documento de volta."""
    out = io.StringIO()
    _yaml().dump(document, out)
    return out.getvalue()


def _address(text: str) -> Any:
    """Mantém um texto `0x` como número escrito em hexadecimal."""
    found = _HEX.fullmatch(text)
    if found is None:
        return text
    return HexCapsInt(int(text, 16), width=len(found[1]))


def _mapping(values: dict[str, Any]) -> CommentedMap:
    """Cria um mapeamento em bloco do documento."""
    made = CommentedMap()
    for key, item in values.items():
        made[key] = to_yaml(item)
    return made


def _sequence(items: list[Any]) -> CommentedSeq:
    """Cria uma lista. Sem mapeamentos, ela é escrita numa linha."""
    made = CommentedSeq(to_yaml(item) for item in items)
    if not any(isinstance(item, dict) for item in items):
        made.fa.set_flow_style()
    return made


def to_yaml(value: Any) -> Any:
    """Transforma um valor de um pedido JSON num do documento.

    Parameters
    ----------
    value : Any
        O valor. Um texto como `0x80001000` é um endereço.

    Returns
    -------
    Any
        O valor a colocar no documento.
    """
    if isinstance(value, str):
        return _address(value)
    if isinstance(value, dict):
        return _mapping(cast("dict[str, Any]", value))
    if isinstance(value, list):
        return _sequence(cast("list[Any]", value))
    return value


def to_json(node: Any) -> Any:
    """Transforma um nó do documento num valor JSON.

    Parameters
    ----------
    node : Any
        Um valor do documento.

    Returns
    -------
    Any
        O mesmo valor. Um número escrito em hexadecimal vem como o texto
        `0x` dele.
    """
    if isinstance(node, dict):
        return {
            str(key): to_json(item)
            for key, item in cast("dict[Any, Any]", node).items()
        }
    if isinstance(node, list):
        return [to_json(item) for item in cast("list[Any]", node)]
    if isinstance(node, HexInt | HexCapsInt):
        return f"0x{int(node):0{_width(node)}X}"
    if isinstance(node, ScalarInt):
        return int(node)
    return node


def _width(number: ScalarInt) -> int:
    """Dá com quantos dígitos um número foi escrito."""
    return int(vars(number).get("_width") or 1)


@dataclass(frozen=True)
class Change:
    """Uma operação do `platform apply`.

    Parameters
    ----------
    op : str
        `set`, `delete` ou `rename`.
    path : tuple of (str or int)
        Chaves de mapeamentos e índices de listas.
    value : Any
        O que o `set` escreve.
    to : str
        A nova chave do `rename`.
    """

    op: str
    path: tuple[str | int, ...]
    value: Any = None
    to: str = ""


def read_change(raw: Any) -> Change:
    """Lê um item de `changes`.

    Parameters
    ----------
    raw : Any
        O item.

    Returns
    -------
    Change
        A operação.

    Raises
    ------
    ApiError
        `invalid_request` quando o item está malformado.
    """
    item = cast("dict[str, Any]", raw) if isinstance(raw, dict) else {}
    op = item.get("op")
    listed = item.get("path")
    path = cast("list[Any]", listed) if isinstance(listed, list) else []
    keys = all(type(key) in (str, int) for key in path)
    complete = (op != "set" or "value" in item) and (
        op != "rename" or isinstance(item.get("to"), str)
    )
    if op not in _OPS or not path or not keys or not complete:
        raise ApiError("invalid_request", f"bad change: {item}")
    return Change(
        str(op), tuple(path), item.get("value"), str(item.get("to", ""))
    )


def _child(node: Any, key: str | int, *, create: bool) -> Any:
    """Entra num mapeamento ou lista e cria o mapeamento se pedido."""
    if isinstance(node, CommentedMap):
        if key not in node and create:
            node[key] = CommentedMap()
        return node[key]
    items = cast("CommentedSeq", node)
    if create and key == len(items):
        items.append(CommentedMap())
    return items[cast("int", key)]


def _parent(document: CommentedMap, change: Change) -> Any:
    """Acha o nó que guarda a última chave de uma mudança."""
    node: Any = document
    for key in change.path[:-1]:
        node = _child(node, key, create=change.op == "set")
    return node


def _set(parent: Any, key: str | int, value: Any) -> None:
    """Escreve um valor num mapeamento ou numa lista."""
    if isinstance(parent, CommentedSeq) and key == len(parent):
        parent.append(to_yaml(value))
        return
    holder: Any = parent
    holder[key] = to_yaml(value)


def _rename(parent: Any, key: str, to: str) -> None:
    """Troca a chave de um mapeamento sem mudá-la de lugar."""
    mapping = cast("CommentedMap", parent)
    if to in mapping:
        raise ApiError("invalid_request", f"{to!r} already exists")
    position = list(mapping).index(key)
    value = mapping.pop(key)
    mapping.insert(position, to, value)


def apply_change(document: CommentedMap, change: Change) -> None:
    """Faz uma mudança no documento.

    Parameters
    ----------
    document : CommentedMap
        O documento, alterado no lugar.
    change : Change
        A operação.

    Raises
    ------
    ApiError
        `invalid_request` quando o caminho não leva a lugar algum.
    """
    key = change.path[-1]
    try:
        parent = _parent(document, change)
        if change.op == "set":
            _set(parent, key, change.value)
        elif change.op == "delete":
            del parent[key]
        else:
            _rename(parent, str(key), change.to)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        if isinstance(error, ApiError):
            raise
        raise ApiError(
            "invalid_request", f"no such path: {list(change.path)}"
        ) from error
