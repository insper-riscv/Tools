"""The defaults of a project, which the `Platform` holds.

`targets/<target>.yaml` has what every board shares, among it the
peripherals a project can ask for, and `boards/<board>/defaults.yaml`
has the memories of a new project on the board. Nothing of this is
written in the Tools.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_tools.catalog_location import PLATFORM_FOLDER, boards_folder
from riscv_tools.new_project.data_file import Node, read_data
from riscv_tools.new_project.spec import parse_size

TARGETS_FOLDER = "targets"
# O nome do arquivo de um alvo quando não é o do próprio alvo.
TARGET_FILES = {"asic": "asic-generic"}
BOARD_FILE = "defaults.yaml"
MEMORY_KINDS = ("emulated", "sdram")
SIM_KIND = "onchip"


@dataclass(frozen=True)
class Clock:
    """One clock of the PLL.

    Parameters
    ----------
    mhz : float
        Frequency.
    phase_ps : int or None
        Phase against the reference; None when none is written.
    """

    mhz: float
    phase_ps: int | None = None


@dataclass(frozen=True)
class _PeripheralNeeds:
    """The block of a peripheral and the board roles it needs.

    Parameters
    ----------
    key : str
        Name of the block in `peripherals`.
    block : dict of {str: Any}
        The fields of the block.
    io : str
        The role of `io` of the board it needs; empty for none.
    bus : str
        The role of `buses` it needs; empty for none.
    copy : int
        Which copy of the role of `buses`, from 0.
    """

    key: str
    block: dict[str, Any]
    io: str = ""
    bus: str = ""
    copy: int = 0


@dataclass(frozen=True)
class PeripheralDefault(_PeripheralNeeds):
    """A peripheral a project can ask for by name.

    Besides the fields of `_PeripheralNeeds` (key, block, io, bus and
    copy), it holds the following.

    Parameters
    ----------
    output : str
        The kind of video output it needs; empty for none.
    parameter : str
        The generic of the simulation top that turns it on; empty for
        none.
    width : int
        Pins (or digits) of the role on a target without a board; 0 for
        a block without pins.
    """

    output: str = ""
    parameter: str = ""
    width: int = 0


@dataclass(frozen=True)
class _Placement:
    """Where the memories of a new project start.

    Parameters
    ----------
    boot_base, boot_bytes : int
        The BOOT_MEMORY.
    instr_base : int
        First address of the instruction memory, where the program
        starts.
    data_base : int
        First address of the data memory.
    """

    boot_base: int
    boot_bytes: int
    instr_base: int
    data_base: int


@dataclass(frozen=True)
class MemoryMap(_Placement):
    """Where the new memories start and how the instructions act.

    Besides the fields of `_Placement` (the BOOT_MEMORY, the instruction
    memory and the data memory), it holds the following.

    Parameters
    ----------
    first_latency, next_latency : int
        Cycles of an emulated instruction memory; 0 without one.
    sector_bytes : int
        Erase sector of the instruction memory; 0 without one.
    wait_restart : int
        Address of the wait routine of the loader.
    """

    first_latency: int
    next_latency: int
    sector_bytes: int
    wait_restart: int


@dataclass(frozen=True)
class BoardDefaults:
    """The memories a new project of a board starts with.

    Parameters
    ----------
    rom_kind : str
        Kind of the instruction memory.
    instr_bytes : int
        Its size.
    ram_kind : str
        `sdram` or `emulated`.
    data_bytes : int
        Size of the data memory.
    """

    rom_kind: str
    instr_bytes: int
    ram_kind: str
    data_bytes: int


@dataclass(frozen=True)
class _CoreChoice:
    """The core a target gives a project.

    Parameters
    ----------
    xlen : int
        Width of the core.
    base : str
        `I` or `E`.
    extensions : tuple of str
        The extensions of a project without a profile.
    hints : tuple of str
        The extensions every project gets.
    icache_bits, dcache_bits : int
        Size of each cache.
    """

    xlen: int
    base: str
    extensions: tuple[str, ...]
    hints: tuple[str, ...]
    icache_bits: int
    dcache_bits: int


@dataclass(frozen=True)
class _Surroundings(_CoreChoice):
    """The core of a target and what surrounds it.

    Besides the fields of `_CoreChoice` (width, base, extensions and
    caches), it holds the following.

    Parameters
    ----------
    clocks : dict of {str: Clock}
        The clocks by role.
    memory : MemoryMap
        Where the memories start.
    console : str
        The console of the platform.
    mtime_hz : int
        Frequency of the `mtime` of the CLINT.
    plic_priority_bits : int
        Width of the priority of the PLIC.
    video : dict of {str: Any}
        The `io.video` of a project with video.
    peripherals : dict of {str: PeripheralDefault}
        The peripherals by the name `--peripherals` takes.
    """

    clocks: dict[str, Clock]
    memory: MemoryMap
    console: str
    mtime_hz: int
    plic_priority_bits: int
    video: dict[str, Any]
    peripherals: dict[str, PeripheralDefault]


@dataclass(frozen=True)
class Target(_Surroundings):
    """What the projects of a target share.

    Besides the fields of `_CoreChoice` and `_Surroundings`, it holds
    the following.

    Parameters
    ----------
    clock_hz : int
        Frequency of the clock of the interrupts, when the target has
        no clocks of its own; 0 takes the one of `clocks`.
    memories : BoardDefaults or None
        The memories a project of a board starts with.
    """

    clock_hz: int = 0
    memories: BoardDefaults | None = None


def _size(node: Node, key: str) -> int:
    """Read a size written as a number or as `64K`."""
    return parse_size(str(node.values.get(key)))


def _clocks(node: Node) -> dict[str, Clock]:
    """Read the clocks of a target."""
    found: dict[str, Clock] = {}
    for name in node.values:
        entry = node.node(name)
        phase = (
            entry.number("phase_ps") if "phase_ps" in entry.values else None
        )
        found[name] = Clock(entry.real("mhz"), phase)
    return found


def _memory_map(data: Node) -> MemoryMap:
    """Read where the memories start."""
    memory = data.node("memory")
    boot = memory.node("boot")
    rom = memory.node("instructions")
    first, following, sector = 0, 0, 0
    if "latency" in rom.values:
        latency = rom.node("latency")
        first, following = latency.number("first"), latency.number("next")
        sector = rom.number("sector_bytes")
    return MemoryMap(
        boot.number("base"),
        _size(boot, "size"),
        rom.number("base"),
        memory.node("data").number("base"),
        first,
        following,
        sector,
        data.node("boot").number("wait_restart"),
    )


def _sim_memories(data: Node) -> BoardDefaults | None:
    """Read the memories a target without boards gives itself."""
    memory = data.node("memory")
    sides = [memory.node(name) for name in ("instructions", "data")]
    if "size" not in sides[0].values:
        return None
    rom, ram = (_size(side, "size") for side in sides)
    return BoardDefaults(
        sides[0].text("type"), rom, sides[1].text("type"), ram
    )


def _peripheral(node: Node) -> PeripheralDefault:
    """Read one entry of `peripherals`."""
    optional = {
        key: node.text(key)
        for key in ("io", "bus", "output", "parameter")
        if key in node.values
    }
    copy = node.number("copy") if "copy" in node.values else 0
    width = node.number("width") if "width" in node.values else 0
    return PeripheralDefault(
        node.text("key"),
        node.mapping("block"),
        copy=copy,
        width=width,
        **optional,
    )


_OLD_KEYS = (
    ("core", "type", "xlen"),
    ("cache", "instructions_bits", "l1i_bits"),
    ("cache", "data_bits", "l1d_bits"),
)


def _refuse_old_keys(path: Path, core: Node, cache: Node) -> None:
    """Refuse a key of a target file that has another name."""
    blocks = {"core": core, "cache": cache}
    for block, old, new in _OLD_KEYS:
        if old in blocks[block].values:
            raise ValueError(
                f"{path}: {block}.{old}: the key is called {block}.{new}"
            )


def target_file(workspace: Path, target: str) -> Path:
    """Give the file of the `Platform` with the defaults of a target."""
    name = TARGET_FILES.get(target, target)
    return workspace / PLATFORM_FOLDER / TARGETS_FOLDER / f"{name}.yaml"


def load_target(workspace: Path, target: str) -> Target:
    """Read the defaults of a target from the `Platform`.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.
    target : str
        `fpga`, `simulation` or `asic`.

    Returns
    -------
    Target
        The defaults.

    Raises
    ------
    ValueError
        If the file is missing or lacks a field.
    """
    data = read_data(target_file(workspace, target))
    core = data.node("core")
    cache = data.node("cache")
    _refuse_old_keys(target_file(workspace, target), core, cache)
    interrupts = data.node("interrupts")
    peripherals = data.node("peripherals")
    return Target(
        core.number("xlen"),
        core.text("base"),
        core.names("extensions"),
        core.names("hints"),
        cache.number("l1i_bits"),
        cache.number("l1d_bits"),
        _clocks(data.node("clocks")) if "clocks" in data.values else {},
        _memory_map(data),
        data.text("console"),
        interrupts.number("mtime_hz"),
        interrupts.number("plic_priority_bits"),
        data.mapping("video") if "video" in data.values else {},
        {
            name: _peripheral(peripherals.node(name))
            for name in peripherals.values
        },
        interrupts.number("clock_hz")
        if "clock_hz" in interrupts.values
        else 0,
        _sim_memories(data),
    )


def load_board_defaults(workspace: Path, board: str) -> BoardDefaults:
    """Read the memories of a new project on a board.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.
    board : str
        A board of the catalog.

    Returns
    -------
    BoardDefaults
        The memories.

    Raises
    ------
    ValueError
        If the board has no `defaults.yaml`, or it lacks a field or
        names a kind of memory a new project cannot use.
    """
    data = read_data(boards_folder(workspace) / board / BOARD_FILE)
    memory = data.node("memory")
    sides = [memory.node(name) for name in ("instructions", "data")]
    kinds = [side.text("type") for side in sides]
    if kinds[0] != "emulated" or kinds[1] not in MEMORY_KINDS:
        raise ValueError(
            f"{board}/{BOARD_FILE}: a new project has an emulated "
            "instruction memory and an emulated or sdram data memory"
        )
    rom, ram = (_size(side, "size") for side in sides)
    return BoardDefaults(kinds[0], rom, kinds[1], ram)
