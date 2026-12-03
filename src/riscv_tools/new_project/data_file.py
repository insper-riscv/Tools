"""Read a data file of the `Platform` field by field.

Every field is read with the type it must have, and a problem names the
file and the dotted path of the field.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml


@dataclass(frozen=True)
class Node:
    """A mapping of a data file and where it was read from.

    Parameters
    ----------
    values : dict of {str: Any}
        The mapping.
    where : str
        The file and the dotted path of the mapping.
    """

    values: dict[str, Any]
    where: str

    def _get(self, key: str, kind: type) -> Any:
        """Read a field that must be there with one type."""
        value = self.values.get(key)
        if not isinstance(value, kind) or isinstance(value, bool):
            raise ValueError(f"{self.where}.{key} must be a {kind.__name__}")
        return cast("Any", value)

    def number(self, key: str) -> int:
        """Read a whole number."""
        return int(self._get(key, int))

    def text(self, key: str) -> str:
        """Read a text."""
        return str(self._get(key, str))

    def real(self, key: str) -> float:
        """Read a number that may have a fraction."""
        value = self.values.get(key)
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise ValueError(f"{self.where}.{key} must be a number")
        return value

    def names(self, key: str) -> tuple[str, ...]:
        """Read a list of texts."""
        value: list[Any] = self._get(key, list)
        return tuple(str(item) for item in value)

    def mapping(self, key: str) -> dict[str, Any]:
        """Read a mapping as it is."""
        value: dict[Any, Any] = self._get(key, dict)
        return {str(name): item for name, item in value.items()}

    def node(self, key: str) -> Node:
        """Read a mapping to read further."""
        return Node(self.mapping(key), f"{self.where}.{key}")


def read_data(path: Path) -> Node:
    """Read a YAML file that holds a mapping.

    Parameters
    ----------
    path : Path
        The file.

    Returns
    -------
    Node
        The mapping.

    Raises
    ------
    ValueError
        If the file is missing, is not YAML or is not a mapping.
    """
    if not path.is_file():
        raise ValueError(f"{path}: the Platform has no such file")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"{path}: invalid YAML ({error})") from error
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a YAML mapping")
    return Node(cast("dict[str, Any]", data), path.name)
