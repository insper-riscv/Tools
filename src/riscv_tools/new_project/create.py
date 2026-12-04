"""Make a whole project: workspace, platform and the project files."""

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
    """What it takes to make a project.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.
    directory : Path
        Folder the project folder is created in.
    make_workspace : Callable of Path
        Creates the workspace in the folder it is given.
    workspace : Path or None
        An existing workspace to use instead of a new one.
    generate : bool
        Whether to generate the files that follow from the platform.
    language : str
        Language of the `README.md`, `pt` or `en`.
    """

    spec: ProjectSpec
    directory: Path
    make_workspace: Callable[[Path], None]
    workspace: Path | None = None
    generate: bool = True
    language: str = "pt"


@dataclass(frozen=True)
class Project:
    """A project that was made.

    Parameters
    ----------
    folder : Path
        The project folder.
    workspace : Path
        The workspace in it.
    created : Created
        The new platform.
    """

    folder: Path
    workspace: Path
    created: Created


class GenerationError(RuntimeError):
    """A generation step that failed after the platform was written.

    Parameters
    ----------
    message : str
        What failed.
    project : Project
        What was made, which stays on disk.
    """

    def __init__(self, message: str, project: Project) -> None:
        """Keep the project that stays on disk."""
        super().__init__(message)
        self.project = project


def _platform(request: Request) -> Project:
    """Make the workspace and the platform in it.

    A project folder this call creates is removed when it fails.

    Parameters
    ----------
    request : Request
        The request.

    Returns
    -------
    Project
        The project with its platform written.

    Raises
    ------
    FileExistsError
        If the project folder already exists.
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
    """Make a project.

    Parameters
    ----------
    request : Request
        The request.

    Returns
    -------
    Project
        The project.

    Raises
    ------
    ValueError
        If a choice is not accepted; nothing stays on disk.
    GenerationError
        If a generation step fails; the project stays on disk.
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
