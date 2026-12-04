"""`project migrate`: cria o projeto de outra placa a partir de um.

O original nunca é escrito. Com `dry_run` o projeto é montado numa
pasta temporária, apagada no fim, de modo que o relatório é o mesmo da
execução de verdade.
"""

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_tools.app_api import base as app_base
from riscv_tools.app_api.envelope import ApiError, Reply
from riscv_tools.board_schema import Catalog
from riscv_tools.migrate.build import CONFIG_FILE, Build
from riscv_tools.migrate.origin import Origin, read_origin
from riscv_tools.new_project.build import (
    Created,
    generation_steps,
    run_steps,
)
from riscv_tools.new_project.fetch import WORKSPACE_FOLDER


@dataclass(frozen=True)
class MigrateRequest:
    """O pedido de uma migração.

    Parameters
    ----------
    source : Path
        A pasta do projeto original.
    board : str
        A placa nova.
    target : Path
        A pasta do projeto novo, que não pode existir.
    base : Path
        A cópia local da base.
    dry_run : bool
        Só relata, sem deixar o projeto novo.
    """

    source: Path
    board: str
    target: Path
    base: Path
    dry_run: bool = False


def _check_folders(source: Path, target: Path) -> None:
    """Recusa uma pasta nova que toque o original."""
    old, new = source.resolve(), target.resolve()
    if new.is_relative_to(old) or old.is_relative_to(new):
        raise ApiError(
            "invalid_request",
            "the new project must be in a folder apart from the original",
        )
    if target.exists() or target.is_symlink():
        raise ApiError("exists", f"{target} already exists")


def _check_board(base: Path, origin: Origin, board: str) -> None:
    """Confere a placa nova contra o catálogo da base."""
    known = Catalog.for_root(base).board_names()
    for name in (board, origin.board):
        if name not in known:
            raise ApiError(
                "unknown_board",
                f"unknown board {name!r}; known: {', '.join(sorted(known))}",
            )
    if board == origin.board:
        raise ApiError(
            "invalid_request", f"the project is already for board {board}"
        )


def _paths(build: Build, target: Path) -> dict[str, Any]:
    """Descreve o projeto novo como o `new-project` faz."""
    folder = Path(build.layout.folder)
    config = (build.folder / CONFIG_FILE).is_file()
    return {
        "project": str(target),
        "workspace": str(target / WORKSPACE_FOLDER),
        "slug": folder.name,
        "platform": (folder / "platform.yaml").as_posix(),
        "config": (folder / CONFIG_FILE).as_posix() if config else None,
        "board": build.board,
    }


def _generate(build: Build, data: dict[str, Any]) -> None:
    """Gera o hardware de um projeto sem pendência que o impeça."""
    created = Created(Path(build.layout.folder), ())
    steps = generation_steps(build.workspace, created, build.board)
    try:
        run_steps(build.workspace, steps)
    except RuntimeError as error:
        raise ApiError("generation_failed", str(error), data=data) from error


def _assemble(origin: Origin, request: MigrateRequest, folder: Path) -> Reply:
    """Monta o projeto em `folder` e escreve o relatório."""
    build = Build(origin, request.board, folder)
    app_base.copy_base(request.base, build.workspace)
    draft = build.hardware()
    found = [*draft.pendings, *build.files()]
    ledger = build.record(found)
    target = request.target.resolve()
    data = _paths(build, target) | {
        "from": ledger.origin,
        "created": not request.dry_run,
        "generated": False,
        "carried": build.carried(),
        "pending": list(ledger.items),
    }
    if not request.dry_run and not ledger.blocking:
        _generate(build, data)
        data["generated"] = True
    notes = tuple(p for p in build.problems if p.severity != "error")
    return Reply(data, notes)


def _create(origin: Origin, request: MigrateRequest) -> Reply:
    """Cria o projeto, apagando-o se a montagem falhar."""
    target = request.target.resolve()
    target.mkdir(parents=True)
    try:
        return _assemble(origin, request, target)
    except ApiError as error:
        # Uma geração que falha deixa o projeto, como no `new-project`.
        if error.code != "generation_failed":
            shutil.rmtree(target, ignore_errors=True)
        raise
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


def migrate(request: MigrateRequest) -> Reply:
    """Migra um projeto para outra placa.

    Parameters
    ----------
    request : MigrateRequest
        O pedido.

    Returns
    -------
    Reply
        O projeto novo, o que foi levado e as pendências.

    Raises
    ------
    ApiError
        Se o projeto, a placa ou a pasta não são aceitos.
    """
    app_base.require(request.base)
    origin = read_origin(request.source.resolve())
    _check_folders(request.source, request.target)
    _check_board(request.base, origin, request.board)
    if not request.dry_run:
        return _create(origin, request)
    with tempfile.TemporaryDirectory(prefix="riscv-migrate-") as folder:
        return _assemble(origin, request, Path(folder))
