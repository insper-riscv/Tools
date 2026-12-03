"""Read, change and write a platform file keeping its comments."""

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
    """Give the reader and writer with the layout of a platform."""
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def load(text: str) -> CommentedMap:
    """Read a document that must be a mapping.

    Parameters
    ----------
    text : str
        The file.

    Returns
    -------
    CommentedMap
        The document, with its comments.

    Raises
    ------
    ApiError
        `invalid_platform` when the text is not a YAML mapping.
    """
    try:
        found = _yaml().load(text)
    except YAMLError as error:
        raise ApiError("invalid_platform", f"invalid YAML: {error}") from error
    if not isinstance(found, CommentedMap):
        raise ApiError("invalid_platform", "the file is not a YAML mapping")
    return found


def dump(document: CommentedMap) -> str:
    """Write a document back."""
    out = io.StringIO()
    _yaml().dump(document, out)
    return out.getvalue()


def _address(text: str) -> Any:
    """Keep a `0x` text as a number written in hexadecimal."""
    found = _HEX.fullmatch(text)
    if found is None:
        return text
    return HexCapsInt(int(text, 16), width=len(found[1]))


def _mapping(values: dict[str, Any]) -> CommentedMap:
    """Make a block mapping of the document."""
    made = CommentedMap()
    for key, item in values.items():
        made[key] = to_yaml(item)
    return made


def _sequence(items: list[Any]) -> CommentedSeq:
    """Make a list; one without mappings is written in one line."""
    made = CommentedSeq(to_yaml(item) for item in items)
    if not any(isinstance(item, dict) for item in items):
        made.fa.set_flow_style()
    return made


def to_yaml(value: Any) -> Any:
    """Turn a value of a JSON request into one of the document.

    Parameters
    ----------
    value : Any
        The value; a text such as `0x80001000` is an address.

    Returns
    -------
    Any
        The value to put in the document.
    """
    if isinstance(value, str):
        return _address(value)
    if isinstance(value, dict):
        return _mapping(cast("dict[str, Any]", value))
    if isinstance(value, list):
        return _sequence(cast("list[Any]", value))
    return value


def to_json(node: Any) -> Any:
    """Turn a node of the document into a JSON value.

    Parameters
    ----------
    node : Any
        A value of the document.

    Returns
    -------
    Any
        The same value; a number written in hexadecimal comes as its
        `0x` text.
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
    """Give how many digits a number was written with."""
    return int(vars(number).get("_width") or 1)


@dataclass(frozen=True)
class Change:
    """One operation of `platform apply`.

    Parameters
    ----------
    op : str
        `set`, `delete` or `rename`.
    path : tuple of (str or int)
        Keys of mappings and indices of lists.
    value : Any
        What `set` writes.
    to : str
        The new key of `rename`.
    """

    op: str
    path: tuple[str | int, ...]
    value: Any = None
    to: str = ""


def read_change(raw: Any) -> Change:
    """Read one item of `changes`.

    Parameters
    ----------
    raw : Any
        The item.

    Returns
    -------
    Change
        The operation.

    Raises
    ------
    ApiError
        `invalid_request` when the item is not well formed.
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
    """Step into a mapping or a list, making a mapping when asked."""
    if isinstance(node, CommentedMap):
        if key not in node and create:
            node[key] = CommentedMap()
        return node[key]
    items = cast("CommentedSeq", node)
    if create and key == len(items):
        items.append(CommentedMap())
    return items[cast("int", key)]


def _parent(document: CommentedMap, change: Change) -> Any:
    """Find the node that holds the last key of a change."""
    node: Any = document
    for key in change.path[:-1]:
        node = _child(node, key, create=change.op == "set")
    return node


def _set(parent: Any, key: str | int, value: Any) -> None:
    """Write a value in a mapping or a list."""
    if isinstance(parent, CommentedSeq) and key == len(parent):
        parent.append(to_yaml(value))
        return
    holder: Any = parent
    holder[key] = to_yaml(value)


def _rename(parent: Any, key: str, to: str) -> None:
    """Change a key of a mapping without moving it."""
    mapping = cast("CommentedMap", parent)
    if to in mapping:
        raise ApiError("invalid_request", f"{to!r} already exists")
    position = list(mapping).index(key)
    value = mapping.pop(key)
    mapping.insert(position, to, value)


def apply_change(document: CommentedMap, change: Change) -> None:
    """Make one change in the document.

    Parameters
    ----------
    document : CommentedMap
        The document, changed in place.
    change : Change
        The operation.

    Raises
    ------
    ApiError
        `invalid_request` when the path does not lead anywhere.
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
