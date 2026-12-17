"""Write the files a project with C programs needs beyond the map.

The `config.yaml` extends the base of the `Platform` for the kind of the
data memory, which brings the toolchain, the runtime and what the host
does with the board; only what follows from the platform is written
here. The `boot_memory.S` includes the generated headers and the common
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
from riscv_tools.new_project.spec import ASIC
from riscv_tools.top_generator.asic import entity_name

BOOT_CORE = "Platform/src/boot/boot_core.S"
RUNTIME = "Platform/runtime"
SIM_CONFIG = "Platform/config/simulation.yaml"
SIM_TOP = "Platform/modular_sim_top"
ASIC_CONFIG = "Platform/config/asic.yaml"
# Os modelos das macros, que só a simulação analisa.
ASIC_MODELS = ("Memory/asic_macro_models", "Peripherals/asic_pad_models")
_UP = "../../../.."


def base_config(ram_kind: str) -> str:
    """Name the base of the `Platform` for a kind of data memory.

    Parameters
    ----------
    ram_kind : str
        `sdram` or `emulated`.

    Returns
    -------
    str
        The file, from the workspace root.
    """
    memory = "data-sdram" if ram_kind == SDRAM else "onchip"
    return f"Platform/config/{memory}.yaml"


def runtime_sources(console: str) -> tuple[str, str]:
    """List the sources of the runtime of a console.

    Parameters
    ----------
    console : str
        `jtag` or `pins`.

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
        `jtag` or `pins`.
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
        f"  specs: {folder}/runtime/rv-fpga.specs\n"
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


def asic_clock_env(
    clocks: dict[str, tuple[float, int]],
) -> dict[str, str]:
    """Give the clock settings of the simulation of an ASIC top.

    Parameters
    ----------
    clocks : dict of {str: tuple of (float, int)}
        Frequency in MHz and phase in picoseconds of `core` and
        `fetch`.

    Returns
    -------
    dict of {str: str}
        The period and how long after the fetch clock the core clock
        starts, in nanoseconds.
    """
    mhz, fetch_ps = clocks["fetch"]
    period = 1000 / mhz
    delay = ((clocks["core"][1] - fetch_ps) / 1000) % period
    return {
        "SIM_CLOCK_PERIOD_NS": f"{period:g}",
        "SIM_DELAYED_CLOCK_NS": f"{delay:g}",
    }


def asic_sim_targets(layout: Layout) -> tuple[str, ...]:
    """List the components a simulation of an ASIC top analyzes."""
    own = f"{REPOSITORY}/{snake(layout.slug)}"
    return (*ASIC_MODELS, f"{own}_map", f"{own}_asic")


def asic_config_text(
    layout: Layout, console: str, clocks: dict[str, tuple[float, int]]
) -> str:
    """Write the `config.yaml` of an ASIC platform.

    Parameters
    ----------
    layout : Layout
        Where the platform lives.
    console : str
        `pins`.
    clocks : dict of {str: tuple of (float, int)}
        Frequency and phase of `core` and `fetch`.

    Returns
    -------
    str
        The file.
    """
    folder = layout.folder
    up = "../" * (folder.count("/") + 1)
    sources = "".join(f"    - {path}\n" for path in runtime_sources(console))
    env = "".join(
        f'    {name}: "{value}"\n'
        for name, value in asic_clock_env(clocks).items()
    )
    return (
        f"# Configuração da plataforma {layout.slug}, {CREATED_MARK}.\n"
        f"extends: {up}{ASIC_CONFIG}\n\n"
        "toolchain:\n"
        f"  specs: {folder}/runtime/rv-fpga.specs\n"
        "memory_map: platform.yaml\n"
        "paths:\n"
        f"  sources:\n{sources}"
        f"  include_dir: {folder}/runtime\n"
        f"  boot_memory: {folder}/runtime/boot_memory.S\n"
        f"  boot_memory_linker_script: {folder}/runtime/boot_memory.ld\n"
        "sim:\n"
        f"  toplevel: {entity_name(layout.slug)}\n"
        f"  targets: [{', '.join(asic_sim_targets(layout))}]\n"
        f"  variant: {ASIC}\n"
        f"  env:\n{env}"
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
        Whether the platform has instruction memory banks.

    Returns
    -------
    str
        The file.
    """
    listed = '#include "instr_banks.h"\n' if banks else ""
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
    board: Board,
    ram_kind: str,
    layout: Layout,
    console: str,
    chips_dir: str = "Memory/chips",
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
        `jtag` or `pins`, which picks the `stdio` of the runtime.
    chips_dir : str, optional
        The `chips` folder from the workspace root.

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
        f"  specs: {folder}/runtime/rv-fpga-bank-a.specs\n"
        "flash_image: {bank: A, version: 1}\n"
        "memory_map: platform.yaml\n"
        "paths:\n"
        f"  sources:\n{sources}"
        f"  include_dir: {folder}/runtime\n"
        f"  boot_memory: {folder}/runtime/boot_memory.S\n"
        f"  boot_memory_linker_script: {folder}/runtime/boot_memory.ld\n"
        "quartus:\n"
        f"  generate: {{platform: {folder}/platform.yaml, out: build, "
        f"boards_dir: Platform/boards, chips_dir: {chips_dir}}}\n"
        f"  project_dir: build/{project}\n"
        f"  project_name: {name}\n"
        f"  sof_file: output_files/{name}.sof\n"
        f"{_jtag_device(board)}{digits}"
    )
