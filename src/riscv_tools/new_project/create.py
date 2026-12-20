"""Monta um projeto inteiro, do espaço de trabalho aos arquivos."""

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.new_project.build import (
    Created,
    create_platform,
    generation_steps,
    run_steps,
)
from riscv_tools.new_project.fetch import WORKSPACE_FOLDER
from riscv_tools.new_project.readme import write_readme
from riscv_tools.new_project.spec import ProjectSpec, validate
from riscv_tools.new_project.starter import write_starter
from riscv_tools.project import Manifest, write_launcher, write_manifest


@dataclass(frozen=True)
class Request:
    """O necessário para montar um projeto.

    Parameters
    ----------
    spec : ProjectSpec
        As escolhas.
    directory : Path
        Pasta em que a pasta do projeto é criada.
    make_workspace : Callable of Path
        Cria o espaço de trabalho na pasta recebida.
    workspace : Path or None
        Um espaço de trabalho existente, usado no lugar de um novo.
    generate : bool
        Se os arquivos que decorrem da plataforma são gerados.
    language : str
        Idioma do `README.md`, `pt` ou `en`.
    """

    spec: ProjectSpec
    directory: Path
    make_workspace: Callable[[Path], None]
    workspace: Path | None = None
    generate: bool = True
    language: str = "pt"


@dataclass(frozen=True)
class Project:
    """Um projeto montado.

    Parameters
    ----------
    folder : Path
        A pasta do projeto.
    workspace : Path
        O espaço de trabalho dentro dela.
    created : Created
        A nova plataforma.
    """

    folder: Path
    workspace: Path
    created: Created


class GenerationError(RuntimeError):
    """Um passo de geração que falhou depois de escrita a plataforma.

    Parameters
    ----------
    message : str
        O que falhou.
    project : Project
        O que foi montado, que continua no disco.
    """

    def __init__(self, message: str, project: Project) -> None:
        super().__init__(message)
        self.project = project


def _platform(request: Request) -> Project:
    """Cria o espaço de trabalho e a plataforma dentro dele.

    Uma pasta de projeto criada por esta chamada é removida se ela
    falhar.

    Parameters
    ----------
    request : Request
        O pedido.

    Returns
    -------
    Project
        O projeto com a plataforma escrita.

    Raises
    ------
    FileExistsError
        Se a pasta do projeto já existir.
    """
    if request.workspace is not None:
        workspace = request.workspace.resolve()
        created = create_platform(workspace, request.spec)
        return Project(workspace.parent, workspace, created)
    slug = request.spec.name
    folder = request.directory.resolve() / slug
    if folder.exists():
        raise FileExistsError(
            f"{folder} already exists (the identifier {slug!r} is "
            "taken; names that differ only in case, accents, spaces or "
            "underscores give the same identifier)"
        )
    workspace = folder / WORKSPACE_FOLDER
    try:
        request.make_workspace(workspace)
        created = create_platform(workspace, request.spec)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return Project(folder, workspace, created)


def create_project(request: Request) -> Project:
    """Monta um projeto.

    Parameters
    ----------
    request : Request
        O pedido.

    Returns
    -------
    Project
        O projeto.

    Raises
    ------
    ValueError
        Se uma escolha não for aceita; nada fica no disco.
    GenerationError
        Se um passo de geração falhar; o projeto continua no disco.
    """
    spec = request.spec
    # A placa e o perfil são conferidos contra o catálogo, que só existe
    # depois do espaço de trabalho.
    validate(spec, [spec.board], [spec.profile] if spec.profile else [])
    project = _platform(request)
    if spec.software:
        write_starter(project.workspace)
    write_manifest(
        project.folder,
        Manifest(
            spec.display,
            spec.name,
            spec.board,
            project.workspace.name,
            project.created.folder.as_posix(),
        ),
    )
    write_launcher(project.folder)
    write_readme(
        project.folder,
        request.language,
        {
            "title": spec.display,
            "slug": spec.name,
            "board": spec.board or spec.target,
            "repo": project.workspace.name,
            "platform": project.created.folder.as_posix(),
        },
    )
    if not request.generate:
        return project
    try:
        run_steps(
            project.workspace,
            generation_steps(project.workspace, project.created, spec.board),
        )
    except RuntimeError as error:
        raise GenerationError(str(error), project) from error
    return project
