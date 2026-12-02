"""Write the `platform.yaml` of a new project.

The file is built from the choices and the board: no existing
platform is read. The clocks are the ones every board closes (a 50 MHz
core, delayed against the instruction fetch), and the memories are the
ones of `riscv_tools.new_project.board_defaults`.
The console is the JTAG UART, which is a peripheral of the table, so the
platform always lists the `uart`.
"""

from dataclasses import dataclass

from riscv_tools.board_schema import Board
from riscv_tools.memory_map.core_profile import legacy_to_core
from riscv_tools.new_project.board_defaults import (
    SDRAM,
    BoardDefaults,
)
from riscv_tools.new_project.layout import (
    Bank,
    flash_banks,
    reserved_bases,
    size_text,
)
from riscv_tools.new_project.naming import snake
from riscv_tools.new_project.offered import block_text
from riscv_tools.new_project.spec import SECTOR_BYTES, ProjectSpec

REPOSITORY = "Project"
CREATED_MARK = "created by `riscv-tools new-project`"
FLASH_BASE = 0x1000
RAM_BASE = 0x40000000
DEFAULT_CACHE_BITS = 32768
# O vídeo entra reduzido: o framebuffer da resolução do modo não cabe
# nos blocos de RAM das placas menores.
_VIDEO_IO = (
    "io:\n  video: {pixel_format: indexed, fb_width: 320, fb_height: 200}\n"
)
_EXTENSIONS = (
    "Zifencei",
    "M",
    "Zicclsm",
    "Zicntr",
    "Zihpm",
    "Zimop",
    "Zicond",
)
_HINTS = ("Zihintntl", "Zihintpause")
_ZICSR_TOKENS = ("zicsr", "zicntr", "zihpm")


@dataclass(frozen=True)
class Layout:
    """Where the new platform lives.

    Parameters
    ----------
    family : str
        Device family of the board, the folder under `src/`.
    slug : str
        Name of the platform.
    """

    family: str
    slug: str

    @property
    def folder(self) -> str:
        """The folder of the platform, from the workspace root."""
        return f"src/{self.family}/{self.slug}"

    @property
    def package(self) -> str:
        """Name of the VHDL package of the memory map."""
        return f"{snake(self.slug)}_map_pkg"

    @property
    def board_component(self) -> str:
        """Name of the component of the board top in `paths.yaml`."""
        return f"{snake(self.slug)}_board"

    @property
    def map_component(self) -> str:
        """Name of the component of the packages in `paths.yaml`."""
        return f"{snake(self.slug)}_map"


def _extensions(spec: ProjectSpec) -> list[str]:
    """List the extensions of the core.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.

    Returns
    -------
    list of str
        The ones of the profile (or the default set), Zifencei, which
        an instruction memory on the bus needs, the hints and, with the
        CLINT and a core with CSRs, the interrupts and what depends on
        them.
    """
    if spec.profile is None:
        found = [*_EXTENSIONS]
        tokens = [name.lower() for name in found]
    else:
        found = list(legacy_to_core(spec.profile, [])["extensions"])
        tokens = spec.profile.lower().split("_")[1:]
    if "zifencei" not in tokens:
        found.append("Zifencei")
    found += _HINTS
    has_csr = any(token in _ZICSR_TOKENS for token in tokens)
    if "clint" in spec.peripherals and has_csr:
        found += ["Interrupts", "AccessFaults"]
        if "zihpm" in tokens:
            found.append("Sscofpmf")
    return found


def _peripherals(spec: ProjectSpec) -> tuple[str, ...]:
    """List the peripherals of the platform, the console included."""
    if "uart" in spec.peripherals:
        return spec.peripherals
    return ("uart", *spec.peripherals)


def _core(spec: ProjectSpec) -> str:
    """Write the `core` block.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.

    Returns
    -------
    str
        The block, `core:` and `profiles:`.
    """
    base = "I"
    width = 32
    if spec.profile is not None:
        core = legacy_to_core(spec.profile, [])
        base, width = core["base"], core["type"]
    listed = "".join(f"    - {name}\n" for name in _extensions(spec))
    return (
        f"core:\n  type: {width}\n  base: {base}\n"
        f"  extensions:\n{listed}"
        "profiles: ../../../Core/profiles/matrix.yaml\n"
    )


def _cache(bits: int) -> str:
    """Write the `cache` of a segment; nothing when it is off."""
    return f"      cache:\n        size_bits: {bits}\n" if bits else ""


def _memory(spec: ProjectSpec, defaults: BoardDefaults) -> str:
    """Write the `memory` block.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.
    defaults : BoardDefaults
        The memories of the board.

    Returns
    -------
    str
        The BOOT_MEMORY, the emulated FLASH and the RAM.
    """
    icache = spec.icache_bits
    dcache = spec.dcache_bits
    return (
        "memory:\n  boot:\n    base: 0x00000000\n    size: 4K\n"
        "  instructions:\n    - type: emulated\n"
        f"      base: 0x{FLASH_BASE:08X}\n"
        f"      size: {size_text(spec.rom_bytes or defaults.flash_bytes)}\n"
        "      on_bus: true\n"
        "      latency: {first: 24, next: 4}\n"
        f"      sector_bytes: {SECTOR_BYTES}\n"
        f"{_cache(DEFAULT_CACHE_BITS if icache is None else icache)}"
        f"  data:\n    - type: {defaults.ram_kind}\n"
        f"      base: 0x{RAM_BASE:08X}\n"
        f"      size: {size_text(spec.ram_bytes or defaults.ram_bytes)}\n"
        "      on_bus: true\n"
        f"{_cache(DEFAULT_CACHE_BITS if dcache is None else dcache)}"
    )


def banks_of(spec: ProjectSpec, defaults: BoardDefaults) -> tuple[Bank, ...]:
    """Split the FLASH of a project into its two banks.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.
    defaults : BoardDefaults
        The memories of the board.

    Returns
    -------
    tuple of Bank
        Banks A and B.
    """
    size = spec.rom_bytes or defaults.flash_bytes
    return flash_banks(FLASH_BASE, size, SECTOR_BYTES)


def _reserved(spec: ProjectSpec, defaults: BoardDefaults) -> str:
    """Write the words the host shares with the program and the boot."""
    words = reserved_bases(RAM_BASE, spec.ram_bytes or defaults.ram_bytes)
    banks = "".join(
        f"    - {{name: {bank.name}, base: 0x{bank.base:08X}, "
        f"size: {size_text(bank.size)}}}\n"
        for bank in banks_of(spec, defaults)
    )
    return (
        "reserved:\n"
        f"  stdout:   {{base: 0x{words['stdout']:08X}, size: 1K+8}}\n"
        f"  tohost:   {{base: 0x{words['tohost']:08X}, size: 8}}\n"
        f"  fromhost: {{base: 0x{words['fromhost']:08X}, size: 8}}\n"
        f"boot:\n  entry: 0x{FLASH_BASE:08X}\n"
        "  wait_restart: 0x00000100\n"
        f"flash:\n  region: FLASH\n  banks:\n{banks}"
        "strict_periph: true\n"
    )


def _clocks(spec: ProjectSpec, defaults: BoardDefaults) -> str:
    """Write the clocks, the console and the `io` section.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.
    defaults : BoardDefaults
        The memories of the board.

    Returns
    -------
    str
        The blocks. The SDRAM controller has its own clock. The `io`
        section only holds the video output: a role of the SoC listed
        there needs a window the platform does not have, and the pins
        of the `gpio` and `seg_display` blocks follow from the blocks.
    """
    memory = "  mem:   {mhz: 100}\n" if defaults.ram_kind == SDRAM else ""
    io = _VIDEO_IO if "video" in spec.peripherals else "io: {}\n"
    return (
        "clocks:\n  core:  {mhz: 50, phase_ps: 8250}\n"
        f"  fetch: {{mhz: 50, phase_ps: 0}}\n{memory}"
        f"console: jtag\n{io}"
    )


def _interrupts(spec: ProjectSpec) -> str:
    """Write the `interrupts` section, for a core that takes them.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.

    Returns
    -------
    str
        The section, empty when the core has no interrupts.
    """
    if "Interrupts" not in _extensions(spec):
        return ""
    text = "interrupts:\n  mtime_hz: 1000000\n"
    if "plic" not in spec.peripherals:
        return text
    return text + (
        "  plic: {priority_bits: 3}\n"
        "  sources:\n    - {name: UART_JTAG, id: 2}\n"
    )


def _generate(spec: ProjectSpec, layout: Layout) -> str:
    """Write what `generate-memory-map` writes from the platform.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.
    layout : Layout
        Where the platform lives.

    Returns
    -------
    str
        The `generate` section and, for a project with programs, the
        `config` one.
    """
    folder = layout.folder
    vhdl = (
        f"  vhdl: {{path: {folder}/{layout.package}.vhd, "
        f"package: {layout.package}, rom: FLASH, ram: RAM}}\n"
        f"  config_pkg: {{path: {folder}/config_pkg.vhd}}\n"
    )
    if not spec.software:
        return f"generate:\n{vhdl}"
    runtime = f"{folder}/runtime"
    specs = "rom: {rom}, ram: RAM, ram_limit: stdout}}"
    banks = "".join(
        f"    - {{path: {runtime}/rv32im-fpga-bank-{bank}.specs, "
        + specs.format(rom=f"BANK_{bank.upper()}_PAYLOAD")
        + "\n"
        for bank in ("a", "b")
    )
    return (
        "generate:\n"
        f"  specs: {{path: {runtime}/rv32im-fpga.specs, "
        + specs.format(rom="FLASH")
        + f"\n  bank_specs:\n{banks}"
        f"  banks_h: {{path: {runtime}/flash_banks.h}}\n"
        f"  boot_ld: {{path: {runtime}/boot_memory.ld}}\n"
        f"  boot_config_h: {{path: {runtime}/boot_config.h}}\n"
        f"  runtime: {{path: {runtime}/memory_map.h, ram: RAM}}\n"
        f"{vhdl}"
        "config:\n  rom: FLASH\n  ram: RAM\n  addr_widths: [boot_memory]\n"
    )


def platform_text(
    spec: ProjectSpec,
    defaults: BoardDefaults,
    layout: Layout,
    board: Board,
) -> str:
    """Write the platform file of a new project.

    Parameters
    ----------
    spec : ProjectSpec
        The choices.
    defaults : BoardDefaults
        The memories of the board.
    layout : Layout
        Where the platform lives.
    board : Board
        The board, which names the peripherals.

    Returns
    -------
    str
        The file.
    """
    header = (
        f"# Platform {spec.display} ({spec.name}), {CREATED_MARK}.\n"
        "# Edit this file and run `riscv-tools generate-memory-map` again.\n"
    )
    return "".join(
        (
            header,
            f"platform: {spec.name}\nboard: auto\n"
            f"boards: [{spec.board}]\n"
            f"top: {REPOSITORY}/{layout.board_component}\n",
            _core(spec),
            _memory(spec, defaults),
            _reserved(spec, defaults),
            _clocks(spec, defaults),
            block_text(_peripherals(spec), board),
            _interrupts(spec),
            _generate(spec, layout),
        )
    )
