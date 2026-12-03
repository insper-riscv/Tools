"""The peripherals a board offers to a new project, by name.

`--peripherals` names what the new platform lists in `peripherals`.
The names follow from the board: the roles of `io`, the roles of
`buses` and the video output. Each one is a block of `peripherals`
with a fixed base, so two projects of a board agree on the addresses.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from riscv_tools.board_schema import Board, BusInstance


@dataclass(frozen=True)
class Offer:
    """A block of `peripherals` a board can have.

    Parameters
    ----------
    key : str
        The name of the block in the platform file.
    fields : tuple of str
        The lines of the block, below the key.
    """

    key: str
    fields: tuple[str, ...]


# Blocos que não dependem da placa.
_COMMON = {
    "uart": Offer("UART", ("base: 0xC0000000", "size: 1K")),
    "clint": Offer("CLINT", ("base: 0xE0000000", "size: 64K")),
    "plic": Offer("PLIC", ("base: 0xF0000000", "size: 4M")),
}
# Nome pedido, papel de `io` da placa e o bloco.
_IO = {
    "ledr": (
        "leds",
        Offer(
            "LEDR",
            ("kind: gpio", "role: leds", "base: 0x80002000", "groups: solo"),
        ),
    ),
    "sw": (
        "switches",
        Offer(
            "SW",
            (
                "kind: gpio",
                "role: switches",
                "base: 0x80003000",
                "groups: all",
            ),
        ),
    ),
    "key": (
        "keys",
        Offer(
            "KEY",
            ("kind: gpio", "role: keys", "base: 0x80004000", "groups: all"),
        ),
    ),
    "hex": (
        "display",
        Offer("HEX", ("kind: seg_display", "base: 0x80005000", "groups: all")),
    ),
    "gpio": (
        "gpio",
        Offer(
            "GPIO",
            (
                "kind: gpio",
                "role: gpio",
                "base: 0x80001000",
                "groups: [[0, 1, 2, 3, 4, 5, 6, 7]]",
            ),
        ),
    ),
}
# Papel de `buses`: o nome pedido, o bloco, o `kind` e a base de cada
# cópia que a placa pode ter.
_BUSES: dict[str, tuple[tuple[str, str, str, int], ...]] = {
    "ps2": (
        ("kbd", "KBD", "ps2", 0x80007000),
        ("mouse", "MOUSE", "ps2", 0x80007100),
    ),
    "sd": (("sd", "SD", "sd_native", 0x80008000),),
    "ir": (("ir", "IR", "ir", 0x80009000),),
    "lcd": (("lcd", "LCD", "lcd", 0x8000A000),),
    "usb": (("usb", "USB", "usb", 0x8000B000),),
    "i2c": (
        ("i2c", "I2C0", "i2c", 0x8000C000),
        ("i2c1", "I2C1", "i2c", 0x8000C100),
    ),
    "audio": (("audio", "AUDIO", "audio", 0x8000D000),),
    "eth": (
        ("eth", "ETH0", "eth", 0x8000E000),
        ("eth1", "ETH1", "eth", 0x8000E100),
    ),
    "tv": (("tv", "TV", "tv", 0x8000F000),),
    "adc": (("adc", "ADC0", "adc", 0x80010000),),
    "spi": (("spi", "SPI0", "spi", 0x80011000),),
    "adxl345": (("accel", "ACCEL", "adxl345", 0x80012000),),
    "hdmi": (("hdmi", "HDMI", "hdmi", 0x80200000),),
    "serial": (("serial", "SERIAL", "uart", 0x80220000),),
    "hdmi_audio": (("hdmi_audio", "HDMI_AUDIO", "hdmi_audio", 0x80240000),),
    "hdmi_tmds": (("hdmi_tmds", "HDMI_TMDS", "hdmi_tmds", 0x80200000),),
    "wifi": (("wifi", "WIFI", "wifi", 0x80013000),),
    "mipi": (("mipi", "MIPI", "mipi", 0x80014000),),
}
_VIDEO = Offer("VIDEO", ("kind: video", "base: 0x80100000"))
_MII_PIN = "tx_clk"


def _extra(role: str, index: int, bus: BusInstance) -> list[str]:
    """Give the fields of a bus block that follow from its pins.

    Parameters
    ----------
    role : str
        The role of `buses`.
    index : int
        Which copy of the role.
    bus : BusInstance
        The pins of that copy.

    Returns
    -------
    list of str
        The extra lines of the block.
    """
    fields = {
        "ps2": f"device: {'mouse' if index else 'keyboard'}",
        "adc": f"chip: {bus.chip}",
        "adxl345": f"three_wire: {str(bus.signal('miso') is None).lower()}",
        "spi": "cs_count: 1",
    }
    if role in fields:
        return [fields[role]]
    if role == "eth" and bus.signal(_MII_PIN) is None:
        return ["mode: rgmii"]
    if role == "serial" and bus.signal("cts") is not None:
        return ["has_flow_control: true"]
    return []


def _bus_offers(board: Board) -> dict[str, Offer]:
    """List the blocks of the roles of `buses` of a board.

    Parameters
    ----------
    board : Board
        The board.

    Returns
    -------
    dict of {str: Offer}
        The blocks by name. A board with one pair of PS/2 pins offers
        the keyboard only.
    """
    found: dict[str, Offer] = {}
    for role, copies in _BUSES.items():
        for index, (bus, entry) in enumerate(
            zip(board.buses.get(role, ()), copies, strict=False)
        ):
            name, key, kind, base = entry
            fields = [f"kind: {kind}", *_extra(role, index, bus)]
            found[name] = Offer(key, (*fields, f"base: 0x{base:08X}"))
    return found


def offered(board: Board) -> dict[str, Offer]:
    """List the peripherals a new platform of a board can ask for.

    Parameters
    ----------
    board : Board
        The board.

    Returns
    -------
    dict of {str: Offer}
        The blocks by the name `--peripherals` takes.
    """
    found = dict(_COMMON)
    found.update(
        {
            name: offer
            for name, (role, offer) in _IO.items()
            if role in board.io
        }
    )
    found.update(_bus_offers(board))
    if board.video is not None and board.video.kind == "vga":
        found["video"] = _VIDEO
    return found


def parse_peripherals(text: str) -> tuple[str, ...]:
    """Read the value of `--peripherals`.

    Parameters
    ----------
    text : str
        The names, separated by commas.

    Returns
    -------
    tuple of str
        The names in lower case, in the order written; whether the
        board offers each one is checked later.

    Raises
    ------
    ValueError
        If a name is repeated.
    """
    names = tuple(n.strip().lower() for n in text.split(",") if n.strip())
    if len(set(names)) != len(names):
        raise ValueError("a peripheral is listed twice")
    return names


def check_offered(names: Iterable[str], board: Board) -> None:
    """Refuse a peripheral the board does not offer.

    Parameters
    ----------
    names : iterable of str
        The names asked for.
    board : Board
        The board.

    Raises
    ------
    ValueError
        Naming the first unknown one and what the board offers.
    """
    known = offered(board)
    unknown = [name for name in names if name not in known]
    if unknown:
        raise ValueError(
            f"board {board.board} has no peripheral {unknown[0]!r}; it "
            f"offers: {', '.join(known)}"
        )


def block_text(names: Iterable[str], board: Board) -> str:
    """Write the `peripherals` block of the platform file.

    Parameters
    ----------
    names : iterable of str
        The names of the blocks; none gives `peripherals: {}`.
    board : Board
        The board.

    Returns
    -------
    str
        The block, ending in a line break, in the order of the names
        (which is the order of the indexes).
    """
    known = offered(board)
    entries = [known[name] for name in names]
    if not entries:
        return "peripherals: {}\n"
    lines = ["peripherals:"]
    for entry in entries:
        lines.append(f"  {entry.key}:")
        lines += [f"    {field}" for field in entry.fields]
    return "\n".join(lines) + "\n"
