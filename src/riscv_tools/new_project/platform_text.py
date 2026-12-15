"""Write the `platform.yaml` of a new project.

The file is built from the choices, from the board and from the defaults
the `Platform` holds: no existing platform is read. The console is a
UART of the table of peripherals, through the JTAG or on two pins, so
the platform always lists the `uart`.
"""

from dataclasses import dataclass

from riscv_tools.memory_map.core_profile import legacy_to_core
from riscv_tools.new_project.layout import (
    Bank,
    instr_banks,
    reserved_bases,
    size_text,
)
from riscv_tools.new_project.naming import snake
from riscv_tools.new_project.offered import Offer, block_text
from riscv_tools.new_project.spec import (
    ASIC,
    FPGA,
    SIMULATION,
    ProjectSpec,
)
from riscv_tools.new_project.target_data import (
    SIM_KIND,
    BoardDefaults,
    Clock,
    Target,
)

REPOSITORY = "Project"
SIM_PACKAGE = "modular_map_pkg"
CREATED_MARK = "created by `riscv-tools new-project`"
SDRAM = "sdram"
_ZICSR_TOKENS = ("zicsr", "zicntr", "zihpm")
# A fonte do PLIC de cada console, fixa no SoC (`LINE_UART` e
# `LINE_UART_JTAG`).
UART_SOURCES = {"jtag": ("UART_JTAG", 2), "pinos": ("UART", 1)}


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
        """Name of the VHDL package of the memory map.

        The simulation top of the `Platform` uses the package by a fixed
        name, so every simulated platform generates it under that name.
        """
        if self.family == SIMULATION:
            return SIM_PACKAGE
        return f"{snake(self.slug)}_map_pkg"

    @property
    def board_component(self) -> str:
        """Name of the component of the board top in `paths.yaml`."""
        return f"{snake(self.slug)}_board"

    @property
    def map_component(self) -> str:
        """Name of the component of the packages in `paths.yaml`."""
        return f"{snake(self.slug)}_map"


@dataclass(frozen=True)
class Choices:
    """Everything the new platform file is written from.

    Parameters
    ----------
    spec : ProjectSpec
        The choices of the person.
    target : Target
        The defaults of the target.
    board : BoardDefaults
        The memories of the board.
    offers : dict of {str: Offer}
        The peripherals the board offers.
    """

    spec: ProjectSpec
    target: Target
    board: BoardDefaults
    offers: dict[str, Offer]

    @property
    def instr_bytes(self) -> int:
        """Size of the instruction memory."""
        return self.spec.instr_bytes or self.board.instr_bytes

    @property
    def data_bytes(self) -> int:
        """Size of the data memory."""
        return self.spec.data_bytes or self.board.data_bytes

    @property
    def console(self) -> str:
        """The console of the platform."""
        return self.spec.console or self.target.console

    @property
    def peripherals(self) -> tuple[str, ...]:
        """The peripherals of the platform, the console included."""
        if "uart" in self.spec.peripherals:
            return self.spec.peripherals
        return ("uart", *self.spec.peripherals)


def extensions(choices: Choices) -> list[str]:
    """List the extensions of the core.

    Parameters
    ----------
    choices : Choices
        The choices.

    Returns
    -------
    list of str
        The ones of the profile (or the default set), Zifencei, which
        an instruction memory on the bus needs, the hints and, with the
        CLINT and a core with CSRs, the interrupts and what depends on
        them.
    """
    profile = choices.spec.profile
    if profile is None:
        found = list(choices.target.extensions)
        tokens = [name.lower() for name in found]
    else:
        found = list(legacy_to_core(profile, [])["extensions"])
        tokens = profile.lower().split("_")[1:]
    if "zifencei" not in tokens:
        found.append("Zifencei")
    found += choices.target.hints
    has_csr = any(token in _ZICSR_TOKENS for token in tokens)
    if "clint" in choices.spec.peripherals and has_csr:
        found += ["Interrupts", "AccessFaults"]
        if "zihpm" in tokens:
            found.append("Sscofpmf")
    return found


def _core(choices: Choices) -> str:
    """Write the `core` block and where the profiles are."""
    base, width = choices.target.base, choices.target.xlen
    if choices.spec.profile is not None:
        core = legacy_to_core(choices.spec.profile, [])
        base, width = core["base"], core["type"]
    listed = "".join(f"    - {name}\n" for name in extensions(choices))
    return (
        f"core:\n  type: {width}\n  base: {base}\n"
        f"  extensions:\n{listed}"
        "profiles: ../../../Core/profiles/matrix.yaml\n"
    )


def _cache(bits: int) -> str:
    """Write the `cache` of a segment; nothing when it is off."""
    return f"      cache:\n        size_bits: {bits}\n" if bits else ""


def _memory(choices: Choices) -> str:
    """Write the `memory` block.

    Parameters
    ----------
    choices : Choices
        The choices.

    Returns
    -------
    str
        The BOOT_MEMORY, the instruction memory and the data memory.
    """
    memory = choices.target.memory
    icache = choices.spec.icache_bits
    dcache = choices.spec.dcache_bits
    return (
        f"memory:\n  boot:\n    base: 0x{memory.boot_base:08X}\n"
        f"    size: {size_text(memory.boot_bytes)}\n"
        f"  instructions:\n    - type: {choices.board.rom_kind}\n"
        f"      base: 0x{memory.instr_base:08X}\n"
        f"      size: {size_text(choices.instr_bytes)}\n"
        "      on_bus: true\n"
        f"      latency: {{first: {memory.first_latency}, "
        f"next: {memory.next_latency}}}\n"
        f"      sector_bytes: {memory.sector_bytes}\n"
        f"{_cache(choices.target.icache_bits if icache is None else icache)}"
        f"  data:\n    - type: {choices.board.ram_kind}\n"
        f"      base: 0x{memory.data_base:08X}\n"
        f"      size: {size_text(choices.data_bytes)}\n"
        "      on_bus: true\n"
        f"{_cache(choices.target.dcache_bits if dcache is None else dcache)}"
    )


def banks_of(choices: Choices) -> tuple[Bank, ...]:
    """Split the instruction memory of a project into its two banks."""
    memory = choices.target.memory
    return instr_banks(
        memory.instr_base, choices.instr_bytes, memory.sector_bytes
    )


def _reserved(choices: Choices) -> str:
    """Write the words the host shares with the program and the boot."""
    memory = choices.target.memory
    words = reserved_bases(memory.data_base, choices.data_bytes)
    banks = "".join(
        f"    - {{name: {bank.name}, base: 0x{bank.base:08X}, "
        f"size: {size_text(bank.size)}}}\n"
        for bank in banks_of(choices)
    )
    return (
        "reserved:\n"
        f"  stdout:   {{base: 0x{words['stdout']:08X}, size: 1K+8}}\n"
        f"  tohost:   {{base: 0x{words['tohost']:08X}, size: 8}}\n"
        f"  fromhost: {{base: 0x{words['fromhost']:08X}, size: 8}}\n"
        f"boot:\n  entry: 0x{memory.instr_base:08X}\n"
        f"  wait_restart: 0x{memory.wait_restart:08X}\n"
        f"instr_banks:\n  region: INSTR\n  banks:\n{banks}"
        "strict_periph: true\n"
    )


def _clock(name: str, clock: Clock) -> str:
    """Write one clock."""
    phase = "" if clock.phase_ps is None else f", phase_ps: {clock.phase_ps}"
    return f"  {name}: {{mhz: {clock.mhz}{phase}}}\n"


def _clocks(choices: Choices) -> str:
    """Write the clocks, the console and the `io` section.

    Parameters
    ----------
    choices : Choices
        The choices.

    Returns
    -------
    str
        The blocks. The SDRAM controller has its own clock, `mem`. The
        `io` section only holds the video output: a role of the SoC
        listed there needs a window the platform does not have, and the
        pins of the `gpio` and `seg_display` blocks follow from them.
    """
    sdram = choices.board.ram_kind == SDRAM
    clocks = "".join(
        _clock(name, clock)
        for name, clock in choices.target.clocks.items()
        if name != "mem" or sdram
    )
    io = "io: {}\n"
    if "video" in choices.spec.peripherals:
        fields = ", ".join(
            f"{name}: {value}" for name, value in choices.target.video.items()
        )
        io = f"io:\n  video: {{{fields}}}\n"
    return f"clocks:\n{clocks}console: {choices.console}\n{io}"


def _interrupts(choices: Choices) -> str:
    """Write the `interrupts` section, for a core that takes them."""
    if "Interrupts" not in extensions(choices):
        return ""
    clock = choices.target.clock_hz
    text = "interrupts:\n" + (f"  clock_hz: {clock}\n" if clock else "")
    text += f"  mtime_hz: {choices.target.mtime_hz}\n"
    if "plic" not in choices.spec.peripherals:
        return text
    name, number = UART_SOURCES[choices.console]
    return text + (
        f"  plic: {{priority_bits: {choices.target.plic_priority_bits}}}\n"
        f"  sources:\n    - {{name: {name}, id: {number}}}\n"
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
        f"package: {layout.package}, instr: INSTR, data: DATA}}\n"
        f"  config_pkg: {{path: {folder}/config_pkg.vhd}}\n"
    )
    if not spec.software:
        return f"generate:\n{vhdl}"
    boardless = spec.target != FPGA
    runtime = f"{folder}/runtime"
    specs = "instr: {instr}, data: DATA, data_limit: stdout}}"
    banks = "".join(
        f"    - {{path: {runtime}/rv-fpga-bank-{bank}.specs, "
        + specs.format(instr=f"BANK_{bank.upper()}_PAYLOAD")
        + "\n"
        for bank in ("a", "b")
    )
    banked = (
        ""
        if boardless
        else f"  bank_specs:\n{banks}"
        f"  banks_h: {{path: {runtime}/instr_banks.h}}\n"
    )
    return (
        "generate:\n"
        f"  specs: {{path: {runtime}/rv-fpga.specs, "
        + specs.format(instr="INSTR")
        + f"\n{banked}"
        f"  boot_ld: {{path: {runtime}/boot_memory.ld}}\n"
        f"  boot_config_h: {{path: {runtime}/boot_config.h}}\n"
        f"  runtime: {{path: {runtime}/memory_map.h, data: DATA}}\n"
        f"{vhdl}"
        "config:\n  instr: INSTR\n  data: DATA\n"
        f"  addr_widths: [{'' if boardless else 'boot_memory'}]\n"
    )


def _simulated_memory(choices: Choices) -> str:
    """Write the memories, the host words and the boot of a simulation.

    Parameters
    ----------
    choices : Choices
        The choices.

    Returns
    -------
    str
        `memory` with the memories in the core, `reserved`, `boot` and
        `strict_periph`.
    """
    memory = choices.target.memory
    words = reserved_bases(memory.data_base, choices.data_bytes)
    sides = (
        ("instructions", memory.instr_base, choices.instr_bytes),
        ("data", memory.data_base, choices.data_bytes),
    )
    segments = "".join(
        f"  {side}:\n    - type: {SIM_KIND}\n      base: 0x{base:08X}\n"
        f"      size: {size_text(size)}\n      on_bus: false\n"
        for side, base, size in sides
    )
    return (
        f"memory:\n  boot:\n    base: 0x{memory.boot_base:08X}\n"
        f"    size: {size_text(memory.boot_bytes)}\n{segments}"
        "reserved:\n"
        f"  stdout:   {{base: 0x{words['stdout']:08X}, size: 1K+8}}\n"
        f"  tohost:   {{base: 0x{words['tohost']:08X}, size: 8}}\n"
        f"  fromhost: {{base: 0x{words['fromhost']:08X}, size: 8}}\n"
        f"boot:\n  entry: 0x{memory.instr_base:08X}\n"
        f"  wait_restart: 0x{memory.wait_restart:08X}\n"
        "strict_periph: true\n"
    )


def _asic_pins(choices: Choices) -> str:
    """Write the `asic` section: the width of each role with pins."""
    listed = [
        (name, choices.target.peripherals[name].width)
        for name in ("sw", "key", "display")
        if name in choices.target.peripherals
    ]
    roles = {"sw": "switches", "key": "keys", "display": "display"}
    return "asic:\n" + "".join(
        f"  {roles[name]}: {width}\n" for name, width in listed if width
    )


def _boardless_parts(choices: Choices) -> tuple[str, str]:
    """Write the memories and the clocks of a target without a board."""
    clocks = f"console: {choices.console}\n"
    if choices.spec.target == ASIC:
        listed = "".join(
            _clock(name, clock)
            for name, clock in choices.target.clocks.items()
        )
        clocks = f"clocks:\n{listed}{clocks}{_asic_pins(choices)}"
    return _simulated_memory(choices), clocks


def platform_text(choices: Choices, layout: Layout) -> str:
    """Write the platform file of a new project.

    Parameters
    ----------
    choices : Choices
        What the file is written from.
    layout : Layout
        Where the platform lives.

    Returns
    -------
    str
        The file.
    """
    spec = choices.spec
    header = (
        f"# Platform {spec.display} ({spec.name}), {CREATED_MARK}.\n"
        "# Edit this file and run `riscv-tools generate-memory-map` again.\n"
    )
    if spec.target in (SIMULATION, ASIC):
        first = f"platform: {spec.name}\ntarget: {spec.target}\n"
        memory, clocks = _boardless_parts(choices)
    else:
        first = (
            f"platform: {spec.name}\nboard: auto\n"
            f"boards: [{spec.board}]\n"
            f"top: {REPOSITORY}/{layout.board_component}\n"
        )
        memory = _memory(choices) + _reserved(choices)
        clocks = _clocks(choices)
    return "".join(
        (
            header,
            first,
            _core(choices),
            memory,
            clocks,
            block_text(choices.peripherals, choices.offers),
            _interrupts(choices),
            _generate(spec, layout),
        )
    )
