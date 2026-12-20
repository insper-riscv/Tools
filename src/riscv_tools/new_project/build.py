"""Cria a plataforma de um projeto novo num espaço de trabalho."""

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
    """Encontra a matriz de perfis do Core."""
    return module_folder(workspace, "Core") / MATRIX


def _chips_dir(workspace: Path) -> str:
    """Dá a pasta `chips` do espaço de trabalho, a partir da raiz."""
    memory = module_folder(workspace, "Memory")
    return (memory / "chips").relative_to(workspace).as_posix()


@dataclass(frozen=True)
class Created:
    """O que o `create_platform` criou.

    Parameters
    ----------
    folder : Path
        Pasta da nova plataforma, a partir da raiz do espaço de
        trabalho.
    components : tuple of NewComponent
        Os componentes registrados no `paths.yaml`.
    """

    folder: Path
    components: tuple[NewComponent, ...]

    @property
    def platform(self) -> Path:
        """O `platform.yaml` da nova plataforma."""
        return self.folder / "platform.yaml"


def _offerer(spec: ProjectSpec) -> str:
    """Dá o nome de quem oferece os periféricos de um projeto."""
    named = {SIMULATION: "the simulation", ASIC: "asic"}
    return named.get(spec.target, f"board {spec.board}")


def _checked(
    workspace: Path, spec: ProjectSpec
) -> tuple[Board | None, Choices]:
    """Valida as escolhas contra o espaço de trabalho.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho.
    spec : ProjectSpec
        As escolhas.

    Returns
    -------
    tuple of (Board or None, Choices)
        A placa do projeto, None numa simulação, e aquilo de que a
        plataforma dele é escrita.

    Raises
    ------
    ValueError
        Se uma escolha não for aceita ou faltarem os dados dela na
        `Platform`.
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
    """Escreve o config e o fonte da memória de boot de um projeto."""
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
    """Escreve os arquivos da nova plataforma que uma pessoa edita.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho.
    board : Board or None
        A placa; None numa simulação.
    choices : Choices
        Aquilo de que a plataforma é escrita.
    layout : Layout
        Onde a plataforma fica.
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
    """Deriva os componentes de uma plataforma do topo renderizado.

    Uma simulação tem só os pacotes, porque o topo dela é o da
    `Platform`. O topo de um projeto ASIC é um arquivo da pasta da
    plataforma.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho.
    spec : ProjectSpec
        As escolhas.
    layout : Layout
        Onde a plataforma fica.

    Returns
    -------
    tuple of NewComponent
        O componente dos pacotes e o do topo da placa.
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
    """Monta o componente do topo de uma plataforma ASIC."""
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
    """Escreve e registra a plataforma de um projeto.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho, a pasta que monta a `Platform` e os
        módulos.
    spec : ProjectSpec
        As escolhas do projeto.

    Returns
    -------
    Created
        A nova plataforma.

    Raises
    ------
    ValueError
        Se uma escolha não for aceita; nada é escrito.
    FileExistsError
        Se a plataforma já existir.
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
    """Lista os comandos que geram tudo para a plataforma.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho.
    created : Created
        A nova plataforma.
    board : str
        A placa do projeto; vazia num alvo sem placa, que não tem
        projeto do Quartus.

    Returns
    -------
    list of tuple of (str, list of str)
        Um rótulo e um comando para cada passo, na ordem de execução.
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
    """Executa os passos de geração e para no primeiro que falhar.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho; a pasta de trabalho.
    steps : list of tuple of (str, list of str)
        Os comandos com seus rótulos.

    Raises
    ------
    RuntimeError
        Com o nome do passo que falhou.
    """
    for label, command in steps:
        print(f"==> {label}", flush=True)
        done = run_tool(command, cwd=workspace, check=False, timeout=NO_LIMIT)
        if done.returncode:
            raise RuntimeError(f"step failed: {label}")
