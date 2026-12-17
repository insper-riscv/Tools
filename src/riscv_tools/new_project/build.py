"""Create the platform of a new project inside a workspace."""

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.board_generate.core import GenerateRequest, generate
from riscv_tools.board_schema import Board, Catalog
from riscv_tools.new_project.asic_design import load_design
from riscv_tools.new_project.config_text import (
    asic_config_text,
    boot_memory_text,
    config_text,
    simulation_config_text,
)
from riscv_tools.new_project.naming import snake
from riscv_tools.new_project.offered import check_offered, offered
from riscv_tools.new_project.platform_text import (
    REPOSITORY,
    Choices,
    Layout,
    platform_text,
)
from riscv_tools.new_project.register import (
    PATHS_FILE,
    NewComponent,
    new_paths,
    register_paths,
)
from riscv_tools.new_project.requires import top_requires
from riscv_tools.new_project.spec import (
    ASIC,
    FPGA,
    SIMULATION,
    ChoiceError,
    ProjectSpec,
    validate,
)
from riscv_tools.new_project.target_data import (
    load_board_defaults,
    load_target,
)
from riscv_tools.process import NO_LIMIT, run_tool
from riscv_tools.profiles import find, load_spec
from riscv_tools.repo_walk import module_folder
from riscv_tools.top_generator.asic import render_asic_top

MATRIX = "profiles/matrix.yaml"
SOC = "Platform/soc"


def matrix_file(workspace: Path) -> Path:
    """Find the profile matrix of the Core."""
    return module_folder(workspace, "Core") / MATRIX


def _chips_dir(workspace: Path) -> str:
    """Name the `chips` folder of the workspace, from its root."""
    memory = module_folder(workspace, "Memory")
    return (memory / "chips").relative_to(workspace).as_posix()


@dataclass(frozen=True)
class Created:
    """What `create_platform` made.

    Parameters
    ----------
    folder : Path
        Folder of the new platform, from the workspace root.
    components : tuple of NewComponent
        The components listed in `paths.yaml`.
    """

    folder: Path
    components: tuple[NewComponent, ...]

    @property
    def platform(self) -> Path:
        """The `platform.yaml` of the new platform."""
        return self.folder / "platform.yaml"


def _offerer(spec: ProjectSpec) -> str:
    """Name who offers the peripherals of a project."""
    named = {SIMULATION: "the simulation", ASIC: "asic"}
    return named.get(spec.target, f"board {spec.board}")


def _checked(
    workspace: Path, spec: ProjectSpec
) -> tuple[Board | None, Choices]:
    """Check the choices against the workspace.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.
    spec : ProjectSpec
        The choices.

    Returns
    -------
    tuple of (Board or None, Choices)
        The board of the project, None for a simulation, and what its
        platform is written from.

    Raises
    ------
    ValueError
        If a choice is not accepted or the `Platform` lacks its data.
    """
    catalog = Catalog.for_root(workspace)
    matrix = load_spec(matrix_file(workspace))
    wanted = spec.profile
    names = [wanted] if wanted and find(matrix, wanted) else []
    try:
        validate(spec, catalog.board_names(), names)
    except ChoiceError:
        raise
    except ValueError as error:
        raise ChoiceError("invalid_spec", str(error)) from error
    board = catalog.load_board(spec.board) if spec.target == FPGA else None
    target = load_target(workspace, spec.target)
    offers = offered(board, target)
    try:
        check_offered(spec.peripherals, offers, _offerer(spec))
    except ValueError as error:
        raise ChoiceError("invalid_spec", str(error)) from error
    memories = target.memories if board is None else None
    choices = Choices(
        spec,
        target,
        memories or load_board_defaults(workspace, spec.board),
        offers,
    )
    if board and choices.console == "pins" and not board.console.uart:
        raise ChoiceError(
            "invalid_spec",
            f"board {spec.board} has no UART on pins (console.uart); use "
            "the console jtag",
        )
    return board, choices


def _program_files(
    board: Board | None,
    choices: Choices,
    layout: Layout,
    chips_dir: str,
) -> dict[str, str]:
    """Write the config and the boot memory source of a project."""
    name = choices.spec.name
    if board is not None:
        config = config_text(
            board,
            choices.board.ram_kind,
            layout,
            choices.console,
            chips_dir,
        )
        return {
            "config.yaml": config,
            "runtime/boot_memory.S": boot_memory_text(name),
        }
    if choices.spec.target == ASIC:
        clocks = {
            role: (clock.mhz, clock.phase_ps or 0)
            for role, clock in choices.target.clocks.items()
        }
        return {
            "config.yaml": asic_config_text(layout, choices.console, clocks),
            "runtime/boot_memory.S": boot_memory_text(name, banks=False),
        }
    parameters = tuple(
        entry.parameter
        for entry in choices.target.peripherals.values()
        if entry.parameter
        and entry.key in {choices.offers[n].key for n in choices.peripherals}
    )
    return {
        "config.yaml": simulation_config_text(
            layout, choices.console, parameters
        ),
        "runtime/boot_memory.S": boot_memory_text(name, banks=False),
    }


def _write_platform(
    workspace: Path,
    board: Board | None,
    choices: Choices,
    layout: Layout,
) -> None:
    """Write the files of the new platform that a person edits.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.
    board : Board or None
        The board; None for a simulation.
    choices : Choices
        What the platform is written from.
    layout : Layout
        Where the platform lives.
    """
    spec = choices.spec
    folder = workspace / layout.folder
    folder.mkdir(parents=True)
    files = {"platform.yaml": platform_text(choices, layout)}
    if spec.software:
        chips = _chips_dir(workspace)
        files |= _program_files(board, choices, layout, chips)
        (folder / "runtime").mkdir()
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")


def _components(
    workspace: Path, spec: ProjectSpec, layout: Layout
) -> tuple[NewComponent, ...]:
    """Derive the components of a platform from its rendered top.

    A simulation has only the packages: its top is the one of the
    `Platform`. The top of an ASIC project is a file of the platform
    folder.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.
    spec : ProjectSpec
        The choices.
    layout : Layout
        Where the platform lives.

    Returns
    -------
    tuple of NewComponent
        The component of the packages and the one of the board top.
    """
    sources = (
        f"{layout.folder}/config_pkg.vhd",
        f"{layout.folder}/{layout.package}.vhd",
    )
    packages = NewComponent(
        layout.map_component, ("Common-Components/utils",), sources
    )
    if spec.target == SIMULATION:
        return (packages,)
    if spec.target == ASIC:
        return (packages, _asic_component(workspace, layout))
    rendered = generate(
        GenerateRequest(
            workspace / layout.folder / "platform.yaml",
            spec.board,
            Catalog.for_root(workspace).boards,
            Catalog.for_root(workspace).chips,
        )
    )
    own = (SOC, layout.map_component)
    return (
        packages,
        NewComponent(
            layout.board_component,
            top_requires(workspace, rendered.files, own),
        ),
    )


def _asic_component(workspace: Path, layout: Layout) -> NewComponent:
    """List the component of the top of an ASIC platform."""
    design = load_design(
        workspace, workspace / layout.folder / "platform.yaml"
    )
    text = render_asic_top(design.top)
    own = (SOC, layout.map_component)
    return NewComponent(
        f"{snake(layout.slug)}_asic",
        top_requires(workspace, {f"{design.top.entity}.vhd": text}, own),
        (f"{layout.folder}/{design.top.entity}.vhd",),
    )


def create_platform(workspace: Path, spec: ProjectSpec) -> Created:
    """Write and register the platform of a project.

    Parameters
    ----------
    workspace : Path
        Root of the workspace: the folder that mounts the `Platform`
        and the modules.
    spec : ProjectSpec
        The choices of the project.

    Returns
    -------
    Created
        The new platform.

    Raises
    ------
    ValueError
        If a choice is not accepted; nothing is written.
    FileExistsError
        If the platform already exists.
    """
    board, choices = _checked(workspace, spec)
    family = spec.target if board is None else board.family
    layout = Layout(family, spec.name)
    if (workspace / layout.folder).exists():
        raise FileExistsError(
            f"{layout.folder} already exists (the identifier "
            f"{spec.name!r} is taken; names that differ only in case, "
            "accents, spaces or underscores give the same identifier)"
        )
    paths = workspace / PATHS_FILE
    text = (
        paths.read_text(encoding="utf-8")
        if paths.is_file()
        else new_paths(REPOSITORY)
    )
    # Um nome já registrado é recusado antes de escrever a pasta.
    register_paths(text, (NewComponent(f"{snake(spec.name)}_map", ()),))
    _write_platform(workspace, board, choices, layout)
    try:
        components = _components(workspace, spec, layout)
        updated = register_paths(text, components)
    except Exception:
        shutil.rmtree(workspace / layout.folder)
        raise
    paths.write_text(updated, encoding="utf-8")
    return Created(Path(layout.folder), components)


def generation_steps(
    workspace: Path, created: Created, board: str
) -> list[tuple[str, list[str]]]:
    """List the commands that generate everything for the platform.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.
    created : Created
        The new platform.
    board : str
        The board of the project; empty for a target without one, which
        has no Quartus project.

    Returns
    -------
    list of tuple of (str, list of str)
        A label and a command for each step, in the order they run.
    """
    tool = [
        sys.executable,
        "-m",
        "riscv_tools.cli",
        "--root",
        str(workspace),
    ]
    platform = str(created.platform)
    steps = [
        (
            "memory map",
            [*tool, "generate-memory-map", "--platform", platform],
        ),
        (
            "memory map check",
            [*tool, "check-memory-map", "--platform", platform],
        ),
    ]
    if created.folder.parent.name == ASIC:
        return [
            *steps,
            (
                "ASIC files",
                [*tool, "asic", "generate", "--platform", platform],
            ),
        ]
    if not board:
        return steps
    return [
        *steps,
        (
            "Quartus project",
            [
                *tool,
                "--board",
                board,
                "board",
                "generate",
                "--platform",
                platform,
                "--out",
                "build",
                "--no-boot-image",
            ],
        ),
    ]


def run_steps(workspace: Path, steps: list[tuple[str, list[str]]]) -> None:
    """Run the generation steps, stopping at the first that fails.

    Parameters
    ----------
    workspace : Path
        Root of the workspace; the working folder.
    steps : list of tuple of (str, list of str)
        The labelled commands.

    Raises
    ------
    RuntimeError
        Naming the step that failed.
    """
    for label, command in steps:
        print(f"==> {label}", flush=True)
        done = run_tool(command, cwd=workspace, check=False, timeout=NO_LIMIT)
        if done.returncode:
            raise RuntimeError(f"step failed: {label}")
