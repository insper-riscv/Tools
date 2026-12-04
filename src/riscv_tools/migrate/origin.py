"""Lê o projeto original, sem escrever nada nele."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from riscv_tools.app_api import yaml_doc
from riscv_tools.app_api.envelope import ApiError
from riscv_tools.memory_map import load_platform
from riscv_tools.project import PROJECT_FILE, Manifest, read_manifest


@dataclass(frozen=True)
class Origin:
    """O projeto de que se parte.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O `project.yaml`.
    text : str
        O `platform.yaml`.
    document : dict of {str: Any}
        O mesmo, como JSON.
    loaded : dict of {str: Any}
        A plataforma carregada.
    board : str
        A placa dela.
    """

    project: Path
    manifest: Manifest
    text: str
    document: dict[str, Any]
    loaded: dict[str, Any]
    board: str

    @property
    def workspace(self) -> Path:
        """O espaço de trabalho."""
        return self.manifest.repo_path(self.project)

    @property
    def folder(self) -> Path:
        """A pasta da plataforma, a partir do espaço de trabalho."""
        return Path(self.manifest.platform)

    @property
    def slug(self) -> str:
        """O identificador da plataforma."""
        return self.folder.name


def _refuse(message: str) -> ApiError:
    """Recusa um projeto que não se migra."""
    return ApiError("invalid_request", message)


def _manifest(project: Path) -> Manifest:
    """Lê o `project.yaml` e confere o formato do projeto."""
    path = project / PROJECT_FILE
    if not path.is_file():
        raise ApiError("not_found", f"{project} has no {PROJECT_FILE}")
    manifest = read_manifest(path)
    inside = project.resolve()
    workspace = manifest.repo_path(project).resolve()
    platform = (workspace / manifest.platform).resolve()
    if not workspace.is_relative_to(inside) or workspace == inside:
        raise _refuse(f"{PROJECT_FILE} points outside the project")
    if not platform.is_relative_to(workspace):
        raise _refuse(f"{PROJECT_FILE} points outside the project")
    if not manifest.has_platform_base(project):
        raise _refuse(
            "only a project on the Platform base can be migrated; this one "
            "has the old format"
        )
    return manifest


def read_origin(project: Path) -> Origin:
    """Lê um projeto de placa.

    Parameters
    ----------
    project : Path
        A pasta do projeto.

    Returns
    -------
    Origin
        O que a migração consulta.

    Raises
    ------
    ApiError
        Se a pasta não é um projeto de placa que carrega.
    """
    manifest = _manifest(project)
    file = manifest.repo_path(project) / manifest.platform / "platform.yaml"
    if not file.is_file():
        raise ApiError("not_found", f"no platform file {file}")
    text = file.read_text(encoding="utf-8")
    document = cast("dict[str, Any]", yaml_doc.to_json(yaml_doc.load(text)))
    boards = cast("list[Any]", document.get("boards") or [])
    if not boards:
        raise _refuse("only a project of a board can be migrated")
    try:
        loaded = load_platform(file)
    except (ValueError, KeyError, TypeError) as error:
        raise ApiError(
            "invalid_platform", f"the platform does not load: {error}"
        ) from error
    board = manifest.board or str(boards[0])
    return Origin(project, manifest, text, document, loaded, board)
