"""Acha e lê os arquivos do catálogo de placas.

O catálogo fica em dois lugares. As placas e as famílias estão na pasta
`boards/` do repositório dono das plataformas (ou da pasta `Platform`
que ele monta), e os chips estão na pasta `chips/` do repositório de
memória, dono dos controladores que leem seus tempos. Os arquivos de
chip nomeiam o chip base com `extends: <chip>`, a mesma chave que os
arquivos de configuração usam, lida pelo mesmo código.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from riscv_tools.board_schema.board import parse_board
from riscv_tools.board_schema.chip import parse_chip
from riscv_tools.board_schema.family import parse_family
from riscv_tools.board_schema.fields import SchemaError
from riscv_tools.board_schema.model import (
    Board,
    Chip,
    Family,
    Pin,
    VideoMode,
)
from riscv_tools.board_schema.pins import conflict_pins, parse_pins
from riscv_tools.board_schema.video import parse_video_modes
from riscv_tools.catalog_location import boards_folder
from riscv_tools.config_files import read_with_bases
from riscv_tools.repo_walk import module_folder

NON_BOARD_FOLDERS = frozenset({"families", "calibration"})
VIDEO_MODES_FILE = "video-modes.yaml"


class NotFoundError(LookupError):
    """Uma placa, família ou chip que o catálogo não tem.

    Parameters
    ----------
    kind : str
        `board`, `family` ou `chip`.
    name : str
        O que foi pedido.
    known : list of str
        O que o catálogo tem.
    """

    def __init__(self, kind: str, name: str, known: list[str]) -> None:
        super().__init__(f"{kind} '{name}' not found")
        self.kind = kind
        self.name = name
        self.known = known


def _chip_base(path: Path, ref: str) -> Path:
    """Nomeia o arquivo do chip que um chip estende.

    Parameters
    ----------
    path : Path
        O arquivo de chip que tem a chave `extends`.
    ref : str
        O nome do chip base.

    Returns
    -------
    Path
        O arquivo do chip base, ao lado deste.
    """
    return path.parent / f"{ref}.yaml"


def _names(folder: Path) -> list[str]:
    """Lista os arquivos YAML de uma pasta pelo nome.

    Parameters
    ----------
    folder : Path
        A pasta.

    Returns
    -------
    list of str
        Os nomes sem extensão, ordenados; vazio quando a pasta não
        existe.
    """
    if not folder.is_dir():
        return []
    return sorted(path.stem for path in folder.glob("*.yaml"))


def _yaml(path: Path) -> Any:
    """Lê um arquivo YAML.

    Parameters
    ----------
    path : Path
        O arquivo.

    Returns
    -------
    Any
        O conteúdo lido.

    Raises
    ------
    SchemaError
        Se o arquivo não for um YAML válido.
    """
    try:
        return yaml.safe_load(path.read_text())
    except yaml.YAMLError as error:
        raise SchemaError([f"{path.name}: invalid YAML ({error})"]) from error


@dataclass(frozen=True)
class Catalog:
    """As pastas do catálogo de placas.

    Parameters
    ----------
    boards : Path
        A pasta `boards/`, com uma pasta por placa, `families/` e
        `calibration/`.
    chips : Path
        A pasta `chips/`.
    """

    boards: Path
    chips: Path

    @classmethod
    def for_root(cls, root: Path) -> Catalog:
        """Localiza o catálogo a partir da raiz de um projeto.

        Parameters
        ----------
        root : Path
            A raiz do projeto, seja o repositório das plataformas, que
            monta o repositório de memória como `Memory`, ou o próprio
            repositório de memória.

        Returns
        -------
        Catalog
            As pastas. `Platform/boards` vence `boards`, e
            `Memory/chips` (ou `Platform/Memory/chips`) vence `chips`.
        """
        mounted = module_folder(root, "Memory") / "chips"
        return cls(
            boards_folder(root),
            mounted if mounted.is_dir() else root / "chips",
        )

    def board_names(self) -> list[str]:
        """Lista as placas do catálogo.

        Returns
        -------
        list of str
            As pastas que têm um `board.yaml`, ordenadas.
        """
        if not self.boards.is_dir():
            return []
        return sorted(
            folder.name
            for folder in self.boards.iterdir()
            if folder.name not in NON_BOARD_FOLDERS
            and (folder / "board.yaml").is_file()
        )

    def family_names(self) -> list[str]:
        """Lista as famílias do catálogo.

        Returns
        -------
        list of str
            Os arquivos de família, ordenados.
        """
        return _names(self.boards / "families")

    def chip_names(self) -> list[str]:
        """Lista os chips do catálogo.

        Returns
        -------
        list of str
            Os arquivos de chip, ordenados.
        """
        return _names(self.chips)

    def board_folder(self, name: str) -> Path:
        """Dá a pasta de uma placa.

        Parameters
        ----------
        name : str
            A placa.

        Returns
        -------
        Path
            A pasta.

        Raises
        ------
        NotFoundError
            Se a placa não estiver no catálogo.
        """
        if name not in self.board_names():
            raise NotFoundError("board", name, self.board_names())
        return self.boards / name

    def load_board(self, name: str) -> Board:
        """Lê uma placa.

        Parameters
        ----------
        name : str
            A placa.

        Returns
        -------
        Board
            A placa.

        Raises
        ------
        NotFoundError
            Se a placa não estiver no catálogo.
        SchemaError
            Se o arquivo não seguir o esquema.
        """
        path = self.board_folder(name) / "board.yaml"
        board = parse_board(_yaml(path), f"board {name}")
        if board.board != name:
            raise SchemaError(
                [f"board {name}: field board is '{board.board}'"]
            )
        return board

    def load_pins(self, name: str, board: Board) -> list[Pin]:
        """Lê o arquivo de pinos de uma placa.

        Parameters
        ----------
        name : str
            A placa.
        board : Board
            A placa, que nomeia seu arquivo de pinos.

        Returns
        -------
        list of Pin
            Os sinais.

        Raises
        ------
        SchemaError
            Se o arquivo faltar ou não seguir o esquema.
        """
        path = self.board_folder(name) / board.pins
        if not path.is_file():
            raise SchemaError(
                [f"board {name}: pins file {board.pins} not found"]
            )
        return parse_pins(_yaml(path), f"pins {name}")

    def load_conflicts(self, name: str, board: Board) -> set[str]:
        """Lê os pinos que uma placa declara partilhados entre sinais.

        Parameters
        ----------
        name : str
            A placa.
        board : Board
            A placa, que nomeia seu arquivo de pinos.

        Returns
        -------
        set of str
            Os pinos de `conflicts` no arquivo de pinos.

        Raises
        ------
        SchemaError
            Se o arquivo de pinos não for um YAML válido.
        """
        path = self.board_folder(name) / board.pins
        return conflict_pins(_yaml(path))

    def load_family(self, name: str) -> Family:
        """Lê uma família.

        Parameters
        ----------
        name : str
            A família.

        Returns
        -------
        Family
            A família.

        Raises
        ------
        NotFoundError
            Se a família não estiver no catálogo.
        SchemaError
            Se o arquivo não seguir o esquema.
        """
        if name not in self.family_names():
            raise NotFoundError("family", name, self.family_names())
        path = self.boards / "families" / f"{name}.yaml"
        family = parse_family(_yaml(path), f"family {name}")
        if family.family != name:
            raise SchemaError(
                [f"family {name}: field family is '{family.family}'"]
            )
        return family

    def load_chip(self, name: str) -> Chip:
        """Lê um chip, com a cadeia de `extends` resolvida.

        Parameters
        ----------
        name : str
            O chip.

        Returns
        -------
        Chip
            O chip.

        Raises
        ------
        NotFoundError
            Se o chip não estiver no catálogo.
        SchemaError
            Se o arquivo não seguir o esquema.
        """
        if name not in self.chip_names():
            raise NotFoundError("chip", name, self.chip_names())
        path = self.chips / f"{name}.yaml"
        try:
            merged = read_with_bases(path, _chip_base)
        except (OSError, ValueError, yaml.YAMLError) as error:
            raise SchemaError([f"chip {name}: {error}"]) from error
        chip = parse_chip(merged, f"chip {name}")
        if chip.chip != name:
            raise SchemaError([f"chip {name}: field chip is '{chip.chip}'"])
        return chip

    def load_video_modes(self) -> dict[str, VideoMode]:
        """Lê o catálogo de modos de vídeo.

        Returns
        -------
        dict of str to VideoMode
            Os modos pelo nome; vazio quando o catálogo não tem
            `video-modes.yaml`.

        Raises
        ------
        SchemaError
            Se o arquivo não seguir o esquema.
        """
        path = self.boards / VIDEO_MODES_FILE
        if not path.is_file():
            return {}
        return parse_video_modes(_yaml(path), "video-modes")
