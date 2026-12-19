"""The typed records the board catalog files are read into."""

from dataclasses import dataclass, field
from typing import ClassVar

from riscv_tools.board_schema.delegate import Delegate


@dataclass(frozen=True)
class PllSpec:
    """The PLL of a device family.

    Parameters
    ----------
    ip : str
        The IP that makes the PLL (`altera_pll` or `altpll`).
    vco_mhz : tuple of float
        The lowest and the highest frequency of the oscillator.
    clock_node_pattern : str
        The name of the internal clock nodes (for the constraints).
    outputs_max : int
        The outputs one PLL has.
    """

    ip: str
    vco_mhz: tuple[float, float]
    clock_node_pattern: str
    outputs_max: int


@dataclass(frozen=True)
class FamilyNames:
    """The names of a device family.

    Parameters
    ----------
    family : str
        The identifier (`cyclone-v`).
    quartus_family : str
        The family as Quartus writes it (`Cyclone V`).
    logic_unit : str
        `alm` or `le`.
    """

    family: str
    quartus_family: str
    logic_unit: str


@dataclass(frozen=True)
class BlockRam:
    """The memory blocks of a device family.

    Parameters
    ----------
    kind : str
        The kind of the memory block (`m10k`).
    bits : int
        The bits of one memory block.
    memory_ip : str
        The IP that infers the memories.
    """

    kind: str
    bits: int
    memory_ip: str


@dataclass(frozen=True)
class FamilyFeatures:
    """What a device family has or accepts.

    Parameters
    ----------
    virtual_jtag : bool
        Whether the family has the Virtual JTAG node.
    onchip_flash : str or None
        The IP of the internal FLASH, None when the family has none.
    slew_rate : bool
        Whether the family accepts the `SLEW_RATE` option on the
        3.3 V LVTTL pins (the MAX 10 fitter refuses it).
    qsf : tuple of str
        Assignments the `.qsf` of every project of the family carries
        (the MAX 10 needs its configuration mode for the memories that
        have an initial content).
    """

    virtual_jtag: bool
    onchip_flash: str | None
    slew_rate: bool = True
    qsf: tuple[str, ...] = ()


@dataclass(frozen=True)
class Family:
    """What holds for every device of a family.

    Every field of the groups is also a read-only attribute of the
    family (`family.logic_unit` reads `family.names.logic_unit`).

    Parameters
    ----------
    names : FamilyNames
        The identifier, the Quartus name and the logic unit.
    pll : PllSpec
        The PLL of the family.
    ram : BlockRam
        The memory blocks.
    features : FamilyFeatures
        What the family has or accepts.
    fmax_by_grade : dict of str to float or None
        The core frequency measured for each speed grade, in MHz; None
        for a grade that was not measured.
    calibration : str or None
        The calibration file, relative to the catalog of boards.
    """

    names: FamilyNames
    pll: PllSpec
    ram: BlockRam
    features: FamilyFeatures
    fmax_by_grade: dict[str, float | None]
    calibration: str | None

    family: ClassVar[Delegate[str]] = Delegate("names")
    quartus_family: ClassVar[Delegate[str]] = Delegate("names")
    logic_unit: ClassVar[Delegate[str]] = Delegate("names")
    block_ram_kind: ClassVar[Delegate[str]] = Delegate("ram", "kind")
    block_ram_bits: ClassVar[Delegate[int]] = Delegate("ram", "bits")
    memory_ip: ClassVar[Delegate[str]] = Delegate("ram")
    virtual_jtag: ClassVar[Delegate[bool]] = Delegate("features")
    onchip_flash: ClassVar[Delegate[str | None]] = Delegate("features")
    slew_rate: ClassVar[Delegate[bool]] = Delegate("features")
    qsf: ClassVar[Delegate[tuple[str, ...]]] = Delegate("features")


@dataclass(frozen=True)
class ChipShape:
    """The size and the organization of a memory chip.

    Parameters
    ----------
    words : int
        The words of the chip.
    width : int
        The bits of one word.
    organization : dict of str to int
        Every field of the organization (banks and the address bits of
        the SDRAM included).
    """

    words: int
    width: int
    organization: dict[str, int]


@dataclass(frozen=True)
class ChipTiming:
    """The timings and limits of a memory chip.

    Parameters
    ----------
    timing : dict of str to float
        The timings, with the names of the datasheet.
    io_timing : dict of str to float
        The setup, hold and access times of the pins.
    max_mhz : float or None
        The clock ceiling of the speed grade.
    cas_latency : int or None
        The CAS latency of the SDRAM.
    tck_cl2_ps : int or None
        The shortest clock period of the SDRAM at CAS latency 2; None
        when the catalog does not state it.
    """

    timing: dict[str, float]
    io_timing: dict[str, float]
    max_mhz: float | None
    cas_latency: int | None
    tck_cl2_ps: int | None = None


@dataclass(frozen=True)
class ChipSectors:
    """The erase sectors of a NOR chip.

    Parameters
    ----------
    sector_bytes : int or None
        The erase sector of the NOR.
    boot_sector_bytes : int or None
        The boot sector of the NOR.
    """

    sector_bytes: int | None
    boot_sector_bytes: int | None


@dataclass(frozen=True)
class Chip:
    """A memory chip of the catalog, with its `extends` resolved.

    Every field of the groups is also a read-only attribute of the chip
    (`chip.words` reads `chip.shape.words`).

    Parameters
    ----------
    chip : str
        The name.
    kind : str
        `sdram`, `sram` or `nor`.
    shape : ChipShape
        The words, the width and the organization.
    timings : ChipTiming
        The timings and the limits.
    sectors : ChipSectors
        The sectors of a NOR.
    source : str
        `datasheet` or `inferido`.
    """

    chip: str
    kind: str
    shape: ChipShape
    timings: ChipTiming
    sectors: ChipSectors
    source: str

    words: ClassVar[Delegate[int]] = Delegate("shape")
    width: ClassVar[Delegate[int]] = Delegate("shape")
    organization: ClassVar[Delegate[dict[str, int]]] = Delegate("shape")
    timing: ClassVar[Delegate[dict[str, float]]] = Delegate("timings")
    io_timing: ClassVar[Delegate[dict[str, float]]] = Delegate("timings")
    max_mhz: ClassVar[Delegate[float | None]] = Delegate("timings")
    cas_latency: ClassVar[Delegate[int | None]] = Delegate("timings")
    tck_cl2_ps: ClassVar[Delegate[int | None]] = Delegate("timings")
    sector_bytes: ClassVar[Delegate[int | None]] = Delegate("sectors")
    boot_sector_bytes: ClassVar[Delegate[int | None]] = Delegate("sectors")

    @property
    def capacity_bytes(self) -> int:
        """Give the bytes one chip holds.

        Returns
        -------
        int
            Words times the width in bytes.
        """
        return self.words * self.width // 8


@dataclass(frozen=True)
class JtagDevice:
    """One device of the JTAG chain.

    Parameters
    ----------
    name : str
        The pattern `jtagconfig` prints for it.
    idcode : str
        The IDCODE, in hexadecimal.
    fpga : bool
        Whether it is the FPGA.
    hps : bool
        Whether it is the ARM hard processor system of the device.
    confirmed : str or None
        How the entry was learned (`manual`, `repo`, `inferred` or
        `measured`).
    """

    name: str
    idcode: str
    fpga: bool
    hps: bool = False
    confirmed: str | None = None


@dataclass(frozen=True)
class UsbId:
    """A USB identifier that tells the cable apart before a chain.

    Parameters
    ----------
    usb_id : str
        The `vid:pid` pair.
    state : str
        The state of the cable it stands for.
    confirmed : str
        How the entry was learned.
    """

    usb_id: str
    state: str
    confirmed: str


@dataclass(frozen=True)
class Capacity:
    """One capacity of the device, a count with the unit around it.

    Parameters
    ----------
    kind : str
        The unit or kind (`alm`, `m10k`, `dsp18x18`); empty for a bare
        count.
    total : int or None
        The elements the device has; None when it is not known.
    bits_per_block : int or None
        The bits of one block, for the memory blocks.
    """

    kind: str
    total: int | None
    bits_per_block: int | None = None


@dataclass(frozen=True)
class IoRole:
    """A role of the board's inputs and outputs.

    Parameters
    ----------
    signals : str
        The group of the pins file (`LEDR[9:0]`); the first group when
        the role has several.
    active : str
        `high` or `low`; the roles of general use (`gpio`, `ex_io`,
        `hsmc`, `clock_extra`) have no polarity and say `high`.
    groups : tuple of str
        Every group of the role, in the order the pins of the role are
        numbered; empty means `signals` alone.
    bidirectional : bool
        The pins are bidirectional, so the top makes `inout` ports.
    """

    signals: str
    active: str
    groups: tuple[str, ...] = ()
    bidirectional: bool = False

    @property
    def all_groups(self) -> tuple[str, ...]:
        """List the groups of the role.

        Returns
        -------
        tuple of str
            `groups`, or `signals` alone when there is one group.
        """
        return self.groups or (self.signals,)


@dataclass(frozen=True)
class VideoRole:
    """The video output of the board, from `io.video`.

    Parameters
    ----------
    kind : str
        `vga` or `hdmi`.
    channel_bits : int
        The bits of each color channel the board wires (4 or 8).
    signals : str
        The prefix of the video signals in the pins file (`VGA`).
    default_mode : str
        The mode used when the platform asks for none.
    modes : tuple of str
        The modes the manual of the board specifies.
    """

    kind: str
    channel_bits: int
    signals: str
    default_mode: str
    modes: tuple[str, ...]


@dataclass(frozen=True)
class VideoAxis:
    """The timing of one axis of a video mode, in pixels or lines.

    Parameters
    ----------
    visible : int
        The visible pixels (columns or lines).
    front_porch : int
        The blank before the synchronism.
    sync : int
        The width of the synchronism.
    back_porch : int
        The blank after the synchronism.
    total : int
        The whole period.
    positive : bool
        Whether the synchronism pulse is high (`polarity: positive`).
    """

    visible: int
    front_porch: int
    sync: int
    back_porch: int
    total: int
    positive: bool


@dataclass(frozen=True)
class VideoMode:
    """One entry of the catalog of video modes.

    Parameters
    ----------
    name : str
        The identifier, `<width>x<height>@<hertz>`.
    pixel_clock_mhz : float
        The pixel clock.
    horizontal : VideoAxis
        The timing of a line.
    vertical : VideoAxis
        The timing of a frame.
    """

    name: str
    pixel_clock_mhz: float
    horizontal: VideoAxis
    vertical: VideoAxis

    @property
    def width(self) -> int:
        """Give the visible columns."""
        return self.horizontal.visible

    @property
    def height(self) -> int:
        """Give the visible lines."""
        return self.vertical.visible

    @property
    def refresh_hz(self) -> int:
        """Give the refresh rate written in the name."""
        return int(self.name.rsplit("@", 1)[1])


@dataclass(frozen=True)
class MemoryDevice:
    """A memory the board carries, in the shape each kind needs.

    Parameters
    ----------
    chip : str or None
        The chip of the catalog; None for a memory inside the FPGA.
    chips : int
        The chips in parallel (the SDRAM); 1 for the others.
    bus_width : int or None
        The width wired, for the SRAM and the NOR.
    signals : tuple of str
        The prefixes of the signals in the pins file.
    clk_phase_ps : int or None
        The phase of the clock that leaves for the SDRAM.
    bytes : int or None
        The bytes, for the memories with no chip of the catalog.
    """

    chip: str | None = None
    chips: int = 1
    bus_width: int | None = None
    signals: tuple[str, ...] = ()
    clk_phase_ps: int | None = None
    bytes: int | None = None


@dataclass(frozen=True)
class ClockInput:
    """A clock that enters the board.

    Parameters
    ----------
    name : str
        The name the rest of the file uses.
    signal : str
        The signal of the pins file.
    mhz : float
        The frequency.
    """

    name: str
    signal: str
    mhz: float


@dataclass(frozen=True)
class Jtag:
    """The JTAG side of a board.

    Parameters
    ----------
    cable : str
        The kind of cable.
    cable_name : str or None
        The name `jtagconfig` gives the cable.
    chain : tuple of JtagDevice
        The devices expected in the chain, in order.
    usb : tuple of UsbId
        The USB identifiers of the cable.
    """

    cable: str
    cable_name: str | None
    chain: tuple[JtagDevice, ...]
    usb: tuple[UsbId, ...]


@dataclass(frozen=True)
class Resources:
    """What the device has, from `resources`.

    Parameters
    ----------
    logic : Capacity
        The logic of the device.
    block_ram : Capacity
        The memory blocks.
    multipliers : Capacity
        The multiplier elements.
    plls : int or None
        The PLLs.
    user_pins : int or None
        The user pins of the package.
    """

    logic: Capacity
    block_ram: Capacity
    multipliers: Capacity
    plls: int | None
    user_pins: int | None


@dataclass(frozen=True)
class Clocks:
    """The clocks and the reset of a board.

    Parameters
    ----------
    inputs : tuple of ClockInput
        The clocks that enter.
    reference : str
        The input that feeds the PLL.
    reset_signal : str
        The user reset signal.
    reset_active : str
        `high` or `low`.
    """

    inputs: tuple[ClockInput, ...]
    reference: str
    reset_signal: str
    reset_active: str


@dataclass(frozen=True)
class Console:
    """The console of a board.

    Parameters
    ----------
    default : str
        The default console, `jtag`.
    uart : tuple of str
        The receive and transmit signals of the UART, empty without one.
    """

    default: str
    uart: tuple[str, ...]


@dataclass(frozen=True)
class BusInstance:
    """One copy of a role of the pins of an external peripheral.

    Parameters
    ----------
    pins : tuple of tuple of (str, str)
        The pins of the role as `(name, signal)`, in the order of the
        role in `board.yaml`; the signal is a pin name of the pins file
        or a bus (`SD_DAT[3:0]`).
    chip : str
        The chip the copy wires, for a role that has several (`adc`);
        empty otherwise.
    """

    pins: tuple[tuple[str, str], ...]
    chip: str = ""

    def signal(self, name: str) -> str | None:
        """Find the signal of one pin of the role.

        Parameters
        ----------
        name : str
            The pin of the role (`clk`).

        Returns
        -------
        str or None
            The signal, None when the copy does not wire the pin.
        """
        return dict(self.pins).get(name)


@dataclass(frozen=True)
class BoardIdentity:
    """Who a board is.

    Parameters
    ----------
    board : str
        The identifier.
    name : str
        The commercial name.
    family : str
        The family file.
    device : str
        The complete device name.
    speed_grade : str
        The speed grade.
    target_level : str or None
        The support level aimed at, `N0` to `N4`.
    """

    board: str
    name: str
    family: str
    device: str
    speed_grade: str
    target_level: str | None


@dataclass(frozen=True)
class BoardIo:
    """The inputs, outputs and memories a board offers.

    Parameters
    ----------
    io : dict of str to IoRole
        The roles of inputs and outputs, except the video.
    memories : dict of str to MemoryDevice
        The memories, keyed `sdram`, `sram`, `nor`, `onchip_flash`,
        `serial_flash`.
    console : Console
        The default console and the UART.
    video : VideoRole or None
        The video output; None when the board has none.
    buses : dict of str to tuple of BusInstance
        The pins of each role of the external peripherals (`ps2`, `sd`,
        `i2c` and so on), one instance for each copy the board has.
    connectors : dict of str to tuple of str
        For each debug connector (`MIPI20`, `MICTOR38`), one group of
        signals per header that can take its adapter.
    """

    io: dict[str, IoRole]
    memories: dict[str, MemoryDevice]
    console: Console
    video: VideoRole | None = None
    buses: dict[str, tuple[BusInstance, ...]] = field(
        default_factory=dict[str, tuple[BusInstance, ...]]
    )
    connectors: dict[str, tuple[str, ...]] = field(
        default_factory=dict[str, tuple[str, ...]]
    )


@dataclass(frozen=True)
class BoardFiles:
    """The pins file of a board and the notes about it.

    Parameters
    ----------
    pins : str
        The pins file, relative to the board folder.
    notes : tuple of str
        The traps of the board.
    """

    pins: str = "pins.yaml"
    notes: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Board:
    """What a board offers, from its `board.yaml`.

    Every field of the groups is also a read-only attribute of the
    board (`board.device` reads `board.identity.device`).

    Parameters
    ----------
    identity : BoardIdentity
        Who the board is: identifier, name, family, device, speed grade
        and support level.
    jtag : Jtag
        The cable and the chain.
    resources : Resources
        The capacities of the device.
    clocks : Clocks
        The clocks and the reset.
    offers : BoardIo
        The roles of inputs and outputs, the memories, the console, the
        video and the buses.
    files : BoardFiles
        The pins file and the notes.
    """

    identity: BoardIdentity
    jtag: Jtag
    resources: Resources
    clocks: Clocks
    offers: BoardIo
    files: BoardFiles = field(default_factory=BoardFiles)

    board: ClassVar[Delegate[str]] = Delegate("identity")
    name: ClassVar[Delegate[str]] = Delegate("identity")
    family: ClassVar[Delegate[str]] = Delegate("identity")
    device: ClassVar[Delegate[str]] = Delegate("identity")
    speed_grade: ClassVar[Delegate[str]] = Delegate("identity")
    target_level: ClassVar[Delegate[str | None]] = Delegate("identity")
    io: ClassVar[Delegate[dict[str, IoRole]]] = Delegate("offers")
    memories: ClassVar[Delegate[dict[str, MemoryDevice]]] = Delegate("offers")
    console: ClassVar[Delegate[Console]] = Delegate("offers")
    video: ClassVar[Delegate[VideoRole | None]] = Delegate("offers")
    buses: ClassVar[Delegate[dict[str, tuple[BusInstance, ...]]]] = Delegate(
        "offers"
    )
    connectors: ClassVar[Delegate[dict[str, tuple[str, ...]]]] = Delegate(
        "offers"
    )
    pins: ClassVar[Delegate[str]] = Delegate("files")
    notes: ClassVar[Delegate[tuple[str, ...]]] = Delegate("files")


@dataclass(frozen=True)
class Pin:
    """One signal of a pins file.

    Parameters
    ----------
    name : str
        The signal, with the index in brackets for a bus.
    pin : str
        The pin of the device.
    io_standard : str
        The I/O standard of Quartus.
    direction : str
        `in`, `out` or `inout`.
    confirmed : str
        `manual`, `repo` or `inferred`.
    """

    name: str
    pin: str
    io_standard: str
    direction: str
    confirmed: str
