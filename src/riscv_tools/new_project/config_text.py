"""Write the files a project with C programs needs beyond the map.

The `config.yaml` extends the base of the `Platform` for the kind of the
RAM, which brings the toolchain, the runtime and what the host does
with the board; only what follows from the platform is written here.
The `boot_memory.S` includes the generated headers and the common
loader of the `Platform`.
"""

from riscv_tools.board_schema import Board, role_count
from riscv_tools.new_project.naming import snake
from riscv_tools.new_project.platform_text import (
    CREATED_MARK,
    REPOSITORY,
    SDRAM,
    Layout,
)

BOOT_CORE = "Platform/src/boot/boot_core.S"
RUNTIME = "Platform/runtime"
SIM_CONFIG = "Platform/config/simulation.yaml"
SIM_TOP = "Platform/modular_sim_top"
_UP = "../../../.."


def base_config(ram_kind: str) -> str:
    """Name the base of the `Platform` for a kind of RAM.

    Parameters
    ----------
    ram_kind : str
        `sdram` or `emulated`.

    Returns
    -------
    str
        The file, from the workspace root.
    """
    memory = SDRAM if ram_kind == SDRAM else "internal"
    return f"Platform/config/{memory}.yaml"


def runtime_sources(console: str) -> tuple[str, str]:
    """List the sources of the runtime of a console.

    Parameters
    ----------
    console : str
        `jtag` or `pinos`.

    Returns
    -------
    tuple of (str, str)
        The common `_exit` and the `stdio` of the console, from the
        workspace root.
    """
    return (f"{RUNTIME}/_exit.c", f"{RUNTIME}/{console}/stdio.c")


def simulation_config_text(
    layout: Layout, console: str, parameters: tuple[str, ...]
) -> str:
    """Write the `config.yaml` of a simulated platform.

    Parameters
    ----------
    layout : Layout
        Where the platform lives.
    console : str
        `jtag` or `pinos`.
    parameters : tuple of str
        The generics of the simulation top that turn on the
        peripherals of the platform.

    Returns
    -------
    str
        The file.
    """
    folder = layout.folder
    up = "../" * (folder.count("/") + 1)
    sources = "".join(f"    - {path}\n" for path in runtime_sources(console))
    turned = "".join(f'    {name}: "true"\n' for name in parameters)
    return (
        f"# Configuração da plataforma {layout.slug}, {CREATED_MARK}.\n"
        f"extends: {up}{SIM_CONFIG}\n\n"
        "toolchain:\n"
        f"  specs: {folder}/runtime/rv32im-fpga.specs\n"
        "memory_map: platform.yaml\n"
        "paths:\n"
        f"  sources:\n{sources}"
        f"  include_dir: {folder}/runtime\n"
        f"  boot_memory: {folder}/runtime/boot_memory.S\n"
        f"  boot_memory_linker_script: {folder}/runtime/boot_memory.ld\n"
        "sim:\n"
        f"  targets: [{', '.join(sim_targets(layout))}]\n"
        + (f"  parameters:\n{turned}" if turned else "")
    )


def sim_targets(layout: Layout) -> tuple[str, str]:
    """List the components a simulation analyzes."""
    return (f"{REPOSITORY}/{layout.map_component}", SIM_TOP)


def boot_memory_text(name: str, *, banks: bool = True) -> str:
    """Write the `boot_memory.S` of a platform.

    Parameters
    ----------
    name : str
        Name of the platform.
    banks : bool
        Whether the platform has FLASH banks.

    Returns
    -------
    str
        The file.
    """
    listed = '#include "flash_banks.h"\n' if banks else ""
    return (
        f"/* boot_memory.S da plataforma {name}, {CREATED_MARK}. */\n\n"
        '#include "memory_map.h"\n'
        f"{listed}"
        '#include "boot_config.h"\n\n'
        f'#include "{_UP}/{BOOT_CORE}"\n'
    )


def _jtag_device(board: Board) -> str:
    """Write the JTAG device of the FPGA of a board, if it is listed."""
    for entry in board.jtag.chain:
        if entry.fpga:
            return f"  jtag_device: '@1: {entry.name} (0x{entry.idcode})'\n"
    return ""


def config_text(
    board: Board, ram_kind: str, layout: Layout, console: str
) -> str:
    """Write the `config.yaml` of a platform.

    Parameters
    ----------
    board : Board
        The board.
    ram_kind : str
        `sdram` or `emulated`.
    layout : Layout
        Where the platform lives.
    console : str
        `jtag` or `pinos`, which picks the `stdio` of the runtime.

    Returns
    -------
    str
        The file.
    """
    sources = "".join(f"    - {path}\n" for path in runtime_sources(console))
    folder = layout.folder
    project = f"{layout.slug}-{board.board}"
    name = f"{snake(layout.slug)}_{snake(board.board)}"
    up = "../" * (folder.count("/") + 1)
    display = board.io.get("display")
    digits = ""
    if display is not None:
        digits = f"  display_digits: {role_count(display)}\n"
    return (
        f"# Configuração da plataforma {layout.slug}, {CREATED_MARK}.\n"
        f"extends: {up}{base_config(ram_kind)}\n\n"
        "toolchain:\n"
        f"  specs: {folder}/runtime/rv32im-fpga-bank-a.specs\n"
        "flash_image: {bank: A, version: 1}\n"
        "memory_map: platform.yaml\n"
        "paths:\n"
        f"  sources:\n{sources}"
        f"  include_dir: {folder}/runtime\n"
        f"  boot_memory: {folder}/runtime/boot_memory.S\n"
        f"  boot_memory_linker_script: {folder}/runtime/boot_memory.ld\n"
        "quartus:\n"
        f"  generate: {{platform: {folder}/platform.yaml, out: build, "
        "boards_dir: Platform/boards, chips_dir: Memory/chips}\n"
        f"  project_dir: build/{project}\n"
        f"  project_name: {name}\n"
        f"  sof_file: output_files/{name}.sof\n"
        f"{_jtag_device(board)}{digits}"
    )
