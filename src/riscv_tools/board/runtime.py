"""Monta o ambiente de escolha a partir do host real.

É o único lugar em que a identificação lê o host: os pacotes de placa,
o inventário, o `jtagconfig` e as portas USB. As opções globais
`--board`, `--board-id` e `--cable` da linha de comando (ou
`RISCV_TOOLS_BOARD`, `RISCV_TOOLS_BOARD_ID` e `RISCV_TOOLS_CABLE`, que
uma trava passa ao comando que roda) ficam aqui como a sobreposição de
uma execução.
"""

import os
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools import run_overrides
from riscv_tools.board.errors import BoardError
from riscv_tools.board.inventory import load_inventory
from riscv_tools.board.select import (
    AUTO,
    Environment,
    Request,
    Selection,
    select_board,
)
from riscv_tools.board.usb import port_path
from riscv_tools.board_schema import Board, Catalog, SchemaError
from riscv_tools.jtag.hardware import read_cables

BOARDS_ENV = "RISCV_TOOLS_BOARDS"


def set_override(
    board: str | None, board_id: str | None, cable: str | None
) -> None:
    """Guarda as opções globais de escolha da linha de comando.

    Parameters
    ----------
    board, board_id, cable : str or None
        `--board`, `--board-id` e `--cable`.
    """
    run_overrides.update(board=board, board_id=board_id, cable=cable)


def override_request() -> Request:
    """Retorna as opções de escolha desta execução.

    Returns
    -------
    Request
        A linha de comando primeiro, depois o ambiente.
    """

    def pick(key: str, env: str) -> str | None:
        value = getattr(run_overrides.current(), key)
        return value or os.environ.get(env) or None

    return Request(
        cable=pick("cable", "RISCV_TOOLS_CABLE"),
        board_id=pick("board_id", "RISCV_TOOLS_BOARD_ID"),
        board=pick("board", "RISCV_TOOLS_BOARD"),
    )


def boards_directories(explicit: list[str], root: Path) -> list[Path]:
    """Lista as pastas `boards/` do catálogo a ler.

    Parameters
    ----------
    explicit : list of str
        As opções `--boards-dir`.
    root : Path
        A raiz do projeto.

    Returns
    -------
    list of Path
        As explícitas, as de `RISCV_TOOLS_BOARDS` e depois o catálogo
        (`Platform/boards` ou `boards`) da raiz, do workspace
        `<root>/hardware` e de `<root>/Insper-RISC-V`.
    """
    env = [p for p in os.environ.get(BOARDS_ENV, "").split(os.pathsep) if p]
    return [Path(p) for p in [*explicit, *env]] + [
        Catalog.for_root(root).boards,
        Catalog.for_root(root / "hardware").boards,
        Catalog.for_root(root / "Insper-RISC-V").boards,
    ]


def load_boards(directories: list[Path]) -> dict[str, Board]:
    """Lê todas as placas dos catálogos das pastas.

    Parameters
    ----------
    directories : list of Path
        Pastas `boards/`. Uma ausente é pulada, e de uma placa achada
        duas vezes vale a primeira.

    Returns
    -------
    dict of {str: Board}
        As placas por identificador, ordenadas por ele.

    Raises
    ------
    BoardError
        Um `board.yaml` não segue o esquema.
    """
    found: dict[str, Board] = {}
    for directory in directories:
        catalog = Catalog(directory, directory)
        for name in catalog.board_names():
            try:
                found.setdefault(name, catalog.load_board(name))
            except SchemaError as error:
                raise BoardError(f"board {name}: {error}") from error
    return dict(sorted(found.items()))


def platform_choice(path: Path | None) -> tuple[str | None, tuple[str, ...]]:
    """Lê os campos `board` e `boards` de um platform.yaml.

    Parameters
    ----------
    path : Path or None
        O arquivo de plataforma.

    Returns
    -------
    tuple of (str or None, tuple of str)
        O valor de `board:` e a lista de placas que `auto` pode pegar.
    """
    if path is None:
        return None, ()
    doc = cast(
        dict[str, Any],
        yaml.safe_load(path.read_text(encoding="utf-8")) or {},
    )
    board = doc.get("board")
    allowed = doc.get("boards") or ()
    return (None if board is None else str(board)), tuple(
        str(b) for b in allowed
    )


def build_environment(
    directories: list[Path],
    inventory: Path | None = None,
    host: str | None = None,
) -> Environment:
    """Lê o host e monta o ambiente da escolha.

    Parameters
    ----------
    directories : list of Path
        As pastas `boards/` do catálogo.
    inventory : Path, optional
        O arquivo de inventário no lugar do padrão.
    host : str, optional
        O rótulo do host.

    Returns
    -------
    Environment
        As placas, o inventário, os cabos e as portas.
    """
    return Environment(
        load_boards(directories),
        load_inventory(inventory, host),
        read_cables(),
        port_path,
    )


def select_for_config(cfg: dict[str, Any], root: Path) -> Selection:
    """Escolhe a placa da configuração de um projeto, para o JTAG.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada, da qual usa `quartus.board` e
        `quartus.boards`.
    root : Path
        A raiz do projeto.

    Returns
    -------
    Selection
        A placa escolhida.
    """
    quartus = cfg["quartus"]
    request = override_request()
    env = build_environment(boards_directories([], root))
    return select_board(
        env,
        Request(
            cable=request.cable,
            board_id=request.board_id,
            board=request.board,
            platform_board=quartus.get("board") or AUTO,
            allowed=tuple(quartus.get("boards") or ()),
        ),
    )
