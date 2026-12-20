"""Lê um arquivo de dados da `Platform` campo a campo.

Cada campo é lido com o tipo que precisa ter, e um problema informa o
arquivo e o caminho pontuado do campo.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml


@dataclass(frozen=True)
class Node:
    """Um mapeamento de um arquivo de dados e de onde ele foi lido.

    Parameters
    ----------
    values : dict of {str: Any}
        O mapeamento.
    where : str
        O arquivo e o caminho pontuado do mapeamento.
    """

    values: dict[str, Any]
    where: str

    def _get(self, key: str, kind: type) -> Any:
        """Lê um campo obrigatório de um tipo dado."""
        value = self.values.get(key)
        if not isinstance(value, kind) or isinstance(value, bool):
            raise ValueError(f"{self.where}.{key} must be a {kind.__name__}")
        return cast("Any", value)

    def number(self, key: str) -> int:
        """Lê um número inteiro."""
        return int(self._get(key, int))

    def text(self, key: str) -> str:
        """Lê um texto."""
        return str(self._get(key, str))

    def real(self, key: str) -> float:
        """Lê um número que pode ter parte fracionária."""
        value = self.values.get(key)
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise ValueError(f"{self.where}.{key} must be a number")
        return value

    def names(self, key: str) -> tuple[str, ...]:
        """Lê uma lista de textos."""
        value: list[Any] = self._get(key, list)
        return tuple(str(item) for item in value)

    def mapping(self, key: str) -> dict[str, Any]:
        """Lê um mapeamento como ele está."""
        value: dict[Any, Any] = self._get(key, dict)
        return {str(name): item for name, item in value.items()}

    def node(self, key: str) -> Node:
        """Lê um mapeamento para continuar a leitura dentro dele."""
        return Node(self.mapping(key), f"{self.where}.{key}")


def read_data(path: Path) -> Node:
    """Lê um arquivo YAML que contém um mapeamento.

    Parameters
    ----------
    path : Path
        O arquivo.

    Returns
    -------
    Node
        O mapeamento.

    Raises
    ------
    ValueError
        Se o arquivo não existir, não for YAML ou não for um mapeamento.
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
