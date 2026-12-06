"""Escreve o `config.yaml` do projeto novo a partir do original.

O ponto de partida é o que o `new-project` escreveria na placa nova. O
que a pessoa mudou no original, em relação ao que o `new-project`
escreveria na placa dele, é levado junto e relatado.
"""

from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.app_api import yaml_doc
from riscv_tools.app_api.bank_choice import follow_config
from riscv_tools.board_schema import Board
from riscv_tools.migrate.pending import Pending, keep
from riscv_tools.new_project.config_text import config_text
from riscv_tools.new_project.platform_text import Layout

Leaf = tuple[str, ...]
_SOURCES: Leaf = ("paths", "sources")
# O que só vale na placa em que foi escrito.
_OF_THE_BOARD: tuple[Leaf, ...] = (
    ("quartus", "jtag_device"),
    ("quartus", "display_digits"),
    ("quartus", "project_dir"),
    ("quartus", "project_name"),
    ("quartus", "sof_file"),
)


@dataclass(frozen=True)
class Side:
    """Uma das duas pontas da migração.

    Parameters
    ----------
    board : Board
        A placa.
    layout : Layout
        Onde a plataforma fica.
    document : dict of {str: Any}
        A plataforma, como JSON.
    """

    board: Board
    layout: Layout
    document: dict[str, Any]


def _written(side: Side) -> str:
    """Escreve o `config.yaml` que o `new-project` daria à ponta."""
    data = cast("list[dict[str, Any]]", side.document["memory"]["data"])
    console = str(side.document.get("console", "jtag"))
    text = config_text(
        side.board, str(data[0].get("type")), side.layout, console
    )
    config = yaml_doc.load(text)
    follow_config(config, side.document)
    return yaml_doc.dump(config)


def _leaves(node: Any, path: Leaf = ()) -> dict[Leaf, Any]:
    """Achata os mapas; uma lista é um valor só."""
    if not isinstance(node, dict):
        return {path: node}
    found: dict[Leaf, Any] = {}
    for key, value in cast("dict[str, Any]", node).items():
        found |= _leaves(value, (*path, key))
    return found


def _json(text: str) -> dict[str, Any]:
    """Lê um `config.yaml` como JSON."""
    return cast("dict[str, Any]", yaml_doc.to_json(yaml_doc.load(text)))


def _put(config: Any, path: Leaf, value: Any) -> None:
    """Escreve um valor, criando os mapas do caminho."""
    node = config
    for key in path[:-1]:
        if key not in node:
            node[key] = yaml_doc.to_yaml({})
        node = node[key]
    node[path[-1]] = yaml_doc.to_yaml(value)


def _drop(config: Any, path: Leaf) -> None:
    """Apaga o valor que a pessoa tinha apagado."""
    node: Any = config
    for key in path[:-1]:
        if key not in node:
            return
        node = node[key]
    if path[-1] in node:
        del node[path[-1]]


class _Merge:
    """A mistura do original com o que a placa nova pede.

    Parameters
    ----------
    old : Side
        O que o `new-project` daria à ponta original.
    new : Side
        O que o `new-project` daria à ponta nova.
    """

    def __init__(self, old: Side, new: Side) -> None:
        self.old = old.layout.folder
        self.new = new.layout.folder
        self.before = _leaves(_json(_written(old)))
        self.text = _written(new)
        self.config = yaml_doc.load(self.text)
        self.kept: list[str] = []
        self.lost: list[str] = []

    def moved(self, value: Any) -> Any:
        """Troca a pasta da plataforma antiga pela nova num valor."""
        if isinstance(value, str):
            return value.replace(self.old, self.new)
        if isinstance(value, list):
            return [self.moved(item) for item in cast("list[Any]", value)]
        return value

    def sources(self, value: list[Any]) -> None:
        """Junta as fontes da pessoa às da placa nova."""
        before = cast("list[Any]", self.before.get(_SOURCES, []))
        now = cast("list[Any]", _json(self.text)["paths"]["sources"])
        extra = [self.moved(v) for v in value if v not in before]
        if extra:
            _put(self.config, _SOURCES, [*now, *extra])
            self.kept.append("paths.sources")

    def take(self, path: Leaf, value: Any) -> None:
        """Leva um valor que a pessoa mudou."""
        if path in self.before and self.before[path] == value:
            return
        if path in _OF_THE_BOARD:
            self.lost.append(".".join(path))
        elif path == _SOURCES and isinstance(value, list):
            self.sources(cast("list[Any]", value))
        else:
            _put(self.config, path, self.moved(value))
            self.kept.append(".".join(path))


def _reports(merge: _Merge) -> list[Pending]:
    """Descreve o que a mistura levou e o que deixou."""
    found: list[Pending] = []
    if merge.kept:
        found.append(
            Pending(
                "config_custom",
                "config.yaml keeps your changes in: "
                f"{', '.join(merge.kept)}; check that they hold on the new "
                "board",
                severity="warning",
                options=(keep("keep them"),),
            )
        )
    if merge.lost:
        found.append(
            Pending(
                "config_board",
                "config.yaml had values of the old board that were not "
                f"carried: {', '.join(merge.lost)}",
                severity="warning",
                options=(keep("use the ones of the new board"),),
            )
        )
    return found


def migrate_config(
    actual: str, old: Side, new: Side
) -> tuple[str, list[Pending]]:
    """Escreve o `config.yaml` novo.

    Parameters
    ----------
    actual : str
        O `config.yaml` original.
    old : Side
        A ponta de origem.
    new : Side
        A ponta de destino.

    Returns
    -------
    tuple of (str, list of Pending)
        O arquivo e o que há a relatar.
    """
    merge = _Merge(old, new)
    found = _leaves(_json(actual))
    for path, value in found.items():
        merge.take(path, value)
    for path in merge.before:
        if path not in found and path not in _OF_THE_BOARD:
            _drop(merge.config, path)
    return yaml_doc.dump(merge.config), _reports(merge)
