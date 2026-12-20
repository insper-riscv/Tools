"""Monta o texto do que um projeto com programas C precisa além do mapa.

O `config.yaml` estende o config base da `Platform` para o tipo da
memória de dados, que traz a toolchain, o runtime e o que o host faz com
a placa; o texto só traz o que decorre da plataforma. O `boot_memory.S`
inclui os cabeçalhos gerados e o carregador comum da `Platform`. Quem
chama grava os arquivos.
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
    """Dá o config base da `Platform` para um tipo de memória de dados.

    Parameters
    ----------
    ram_kind : str
        `sdram` ou `emulated`.

    Returns
    -------
    str
        O arquivo, a partir da raiz do espaço de trabalho.
    """
    memory = "data-sdram" if ram_kind == SDRAM else "onchip"
    return f"Platform/config/{memory}.yaml"


def runtime_sources(console: str) -> tuple[str, str]:
    """Lista as fontes do runtime de um console.

    Parameters
    ----------
    console : str
        `jtag` ou `pins`.

    Returns
    -------
    tuple of (str, str)
        O `_exit` comum e o `stdio` do console, a partir da raiz do
        espaço de trabalho.
    """
    return (f"{RUNTIME}/_exit.c", f"{RUNTIME}/{console}/stdio.c")


def simulation_config_text(
    layout: Layout, console: str, parameters: tuple[str, ...]
) -> str:
    """Monta o texto do `config.yaml` de uma plataforma simulada.

    Parameters
    ----------
    layout : Layout
        Onde a plataforma fica.
    console : str
        `jtag` ou `pins`.
    parameters : tuple of str
        Os generics do topo de simulação que ligam os periféricos da
        plataforma.

    Returns
    -------
    str
        O arquivo.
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
    """Dá os ajustes de clock da simulação de um topo ASIC.

    Parameters
    ----------
    clocks : dict of {str: tuple of (float, int)}
        Frequência em MHz e fase em picossegundos de `core` e `fetch`.

    Returns
    -------
    dict of {str: str}
        O período e quanto tempo depois do clock de busca o clock do
        core começa, em nanossegundos.
    """
    mhz, fetch_ps = clocks["fetch"]
    period = 1000 / mhz
    delay = ((clocks["core"][1] - fetch_ps) / 1000) % period
    return {
        "SIM_CLOCK_PERIOD_NS": f"{period:g}",
        "SIM_DELAYED_CLOCK_NS": f"{delay:g}",
    }


def asic_sim_targets(layout: Layout) -> tuple[str, ...]:
    """Lista os componentes analisados na simulação de um topo ASIC."""
    own = f"{REPOSITORY}/{snake(layout.slug)}"
    return (*ASIC_MODELS, f"{own}_map", f"{own}_asic")


def asic_config_text(
    layout: Layout, console: str, clocks: dict[str, tuple[float, int]]
) -> str:
    """Monta o texto do `config.yaml` de uma plataforma ASIC.

    Parameters
    ----------
    layout : Layout
        Onde a plataforma fica.
    console : str
        `pins`.
    clocks : dict of {str: tuple of (float, int)}
        Frequência e fase de `core` e `fetch`.

    Returns
    -------
    str
        O arquivo.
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
    """Lista os componentes analisados numa simulação."""
    return (f"{REPOSITORY}/{layout.map_component}", SIM_TOP)


def boot_memory_text(name: str, *, banks: bool = True) -> str:
    """Monta o texto do `boot_memory.S` de uma plataforma.

    Parameters
    ----------
    name : str
        Nome da plataforma.
    banks : bool
        Se a plataforma tem bancas de memória de instruções.

    Returns
    -------
    str
        O arquivo.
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
    """Monta a linha do `jtag_device` da FPGA da placa, se listado."""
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
    """Monta o texto do `config.yaml` de uma plataforma.

    Parameters
    ----------
    board : Board
        A placa.
    ram_kind : str
        `sdram` ou `emulated`.
    layout : Layout
        Onde a plataforma fica.
    console : str
        `jtag` ou `pins`, que escolhe o `stdio` do runtime.
    chips_dir : str, optional
        A pasta `chips` a partir da raiz do espaço de trabalho.

    Returns
    -------
    str
        O arquivo.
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
