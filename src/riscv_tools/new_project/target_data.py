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
BOARD_FILE = "defaults.yaml"
MEMORY_KINDS = ("emulated", "sdram")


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
class PeripheralDefault:
    """A peripheral a project can ask for by name.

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
    output : str
        The kind of video output it needs; empty for none.
    """

    key: str
    block: dict[str, Any]
    io: str = ""
    bus: str = ""
    copy: int = 0
    output: str = ""


@dataclass(frozen=True)
class MemoryMap:
    """Where the memories of a new project start.

    Parameters
    ----------
    boot_base, boot_bytes : int
        The BOOT_MEMORY.
    rom_base : int
        First address of the FLASH, where the program starts.
    ram_base : int
        First address of the RAM.
    first_latency, next_latency : int
        Cycles of an emulated FLASH.
    sector_bytes : int
        Erase sector of the FLASH.
    wait_restart : int
        Address of the wait routine of the loader.
    """

    boot_base: int
    boot_bytes: int
    rom_base: int
    ram_base: int
    first_latency: int
    next_latency: int
    sector_bytes: int
    wait_restart: int


@dataclass(frozen=True)
class Target:
    """What the projects of a target share.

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

    xlen: int
    base: str
    extensions: tuple[str, ...]
    hints: tuple[str, ...]
    icache_bits: int
    dcache_bits: int
    clocks: dict[str, Clock]
    memory: MemoryMap
    console: str
    mtime_hz: int
    plic_priority_bits: int
    video: dict[str, Any]
    peripherals: dict[str, PeripheralDefault]


@dataclass(frozen=True)
class BoardDefaults:
    """The memories a new project of a board starts with.

    Parameters
    ----------
    rom_kind : str
        Kind of the instruction memory.
    rom_bytes : int
        Its size.
    ram_kind : str
        `sdram` or `emulated`.
    ram_bytes : int
        Size of the RAM.
    """

    rom_kind: str
    rom_bytes: int
    ram_kind: str
    ram_bytes: int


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
    latency = rom.node("latency")
    return MemoryMap(
        boot.number("base"),
        _size(boot, "size"),
        rom.number("base"),
        memory.node("data").number("base"),
        latency.number("first"),
        latency.number("next"),
        rom.number("sector_bytes"),
        data.node("boot").number("wait_restart"),
    )


def _peripheral(node: Node) -> PeripheralDefault:
    """Read one entry of `peripherals`."""
    optional = {
        key: node.text(key)
        for key in ("io", "bus", "output")
        if key in node.values
    }
    copy = node.number("copy") if "copy" in node.values else 0
    return PeripheralDefault(
        node.text("key"), node.mapping("block"), copy=copy, **optional
    )


def load_target(workspace: Path, target: str) -> Target:
    """Read the defaults of a target from the `Platform`.

    Parameters
    ----------
    workspace : Path
        Root of the workspace.
    target : str
        `fpga` or `simulation`.

    Returns
    -------
    Target
        The defaults.

    Raises
    ------
    ValueError
        If the file is missing or lacks a field.
    """
    path = workspace / PLATFORM_FOLDER / TARGETS_FOLDER / f"{target}.yaml"
    data = read_data(path)
    core = data.node("core")
    cache = data.node("cache")
    interrupts = data.node("interrupts")
    peripherals = data.node("peripherals")
    return Target(
        core.number("type"),
        core.text("base"),
        core.names("extensions"),
        core.names("hints"),
        cache.number("instructions_bits"),
        cache.number("data_bits"),
        _clocks(data.node("clocks")),
        _memory_map(data),
        data.text("console"),
        interrupts.number("mtime_hz"),
        interrupts.number("plic_priority_bits"),
        data.mapping("video") if "video" in data.values else {},
        {
            name: _peripheral(peripherals.node(name))
            for name in peripherals.values
        },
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
