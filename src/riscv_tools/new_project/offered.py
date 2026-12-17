"""The peripherals a board offers to a new project, by name.

The names, the blocks and their bases come from the target of the
`Platform`; what depends on the board is whether it has the pins and the
fields that follow from them.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import yaml

from riscv_tools.board_schema import Board, BusInstance
from riscv_tools.new_project.target_data import PeripheralDefault, Target

_HEX_FIELDS = ("base",)


@dataclass(frozen=True)
class Offer:
    """A block of `peripherals` a board can have.

    Parameters
    ----------
    key : str
        The name of the block in the platform file.
    block : dict of {str: Any}
        The fields of the block.
    signals : tuple of str
        The signals of the board the block uses.
    """

    key: str
    block: dict[str, Any]
    signals: tuple[str, ...] = ()


def board_fields(role: str, bus: BusInstance) -> dict[str, Any]:
    """Give the fields of a bus block that the board decides.

    Parameters
    ----------
    role : str
        The role of `buses`.
    bus : BusInstance
        The pins of the copy of the role.

    Returns
    -------
    dict of {str: Any}
        The fields that follow from the pins.
    """
    fixed: dict[str, dict[str, Any]] = {
        "adc": {"chip": bus.chip},
        "adxl345": {"three_wire": bus.signal("miso") is None},
    }
    if role in fixed:
        return fixed[role]
    if role == "eth" and bus.signal("tx_clk") is None:
        return {"mode": "rgmii"}
    if role == "serial" and bus.signal("cts") is not None:
        return {"opt_flow_control": True}
    return {}


def _pin_fields(entry: PeripheralDefault, bus: BusInstance) -> dict[str, Any]:
    """Give the extra fields of a block of a role of `buses`."""
    if entry.bus == "ps2":
        return {"device": "mouse" if entry.copy else "keyboard"}
    return board_fields(entry.bus, bus)


def _on_bus(entry: PeripheralDefault, board: Board) -> Offer | None:
    """Give the offer of a block of a role of `buses`, if it fits."""
    copies = board.buses.get(entry.bus, ())
    if len(copies) <= entry.copy:
        return None
    bus = copies[entry.copy]
    return Offer(
        entry.key,
        {**entry.block, **_pin_fields(entry, bus)},
        tuple(signal for _, signal in bus.pins),
    )


def _signals(entry: PeripheralDefault, board: Board) -> tuple[str, ...] | None:
    """Give the signals a block of `io` or of video takes.

    Returns
    -------
    tuple of str or None
        Empty for a block that needs no pins; None when the board lacks
        what the block needs.
    """
    if entry.io:
        role = board.io.get(entry.io)
        return None if role is None else role.all_groups
    if not entry.output:
        return ()
    video = board.video
    if video is None or video.kind != entry.output:
        return None
    return (video.signals,)


def _on_board(entry: PeripheralDefault, board: Board | None) -> Offer | None:
    """Give the offer of one block of the target on a board.

    Parameters
    ----------
    entry : PeripheralDefault
        The block of the target.
    board : Board or None
        The board; None for a target without one.

    Returns
    -------
    Offer or None
        None when the board lacks what the block needs.
    """
    if board is None:
        needs = entry.io or entry.bus or entry.output
        return None if needs else Offer(entry.key, dict(entry.block))
    if entry.bus:
        return _on_bus(entry, board)
    signals = _signals(entry, board)
    if signals is None:
        return None
    return Offer(entry.key, dict(entry.block), signals)


# Nomes recusados de `--peripherals` e o nome que cada um tem.
_RENAMED = {"ledr": "leds", "sw": "switches", "key": "keys", "hex": "display"}


def offered(board: Board | None, target: Target) -> dict[str, Offer]:
    """List the peripherals a new platform of a board can ask for.

    Parameters
    ----------
    board : Board or None
        The board; None for a target without one.
    target : Target
        The defaults of the target.

    Returns
    -------
    dict of {str: Offer}
        The blocks by the name `--peripherals` takes.
    """
    found = {
        name: _on_board(entry, board)
        for name, entry in target.peripherals.items()
    }
    return {name: offer for name, offer in found.items() if offer is not None}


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


def check_offered(
    names: Iterable[str], offers: dict[str, Offer], what: str
) -> None:
    """Refuse a peripheral that is not offered.

    Parameters
    ----------
    names : iterable of str
        The names asked for.
    offers : dict of {str: Offer}
        What is offered.
    what : str
        The board or the target, for the message.

    Raises
    ------
    ValueError
        Naming the first unknown one and what is offered.
    """
    unknown = [name for name in names if name not in offers]
    if unknown and unknown[0] in _RENAMED:
        raise ValueError(
            f"--peripherals: {unknown[0]!r} is called {_RENAMED[unknown[0]]!r}"
        )
    if unknown:
        raise ValueError(
            f"{what} has no peripheral {unknown[0]!r}; it offers: "
            f"{', '.join(offers)}"
        )


def json_block(block: dict[str, Any]) -> dict[str, Any]:
    """Write the values of a block as the platform file shows them.

    Parameters
    ----------
    block : dict of {str: Any}
        The block.

    Returns
    -------
    dict of {str: Any}
        The same fields, with the addresses as `0x` texts.
    """
    return {
        name: f"0x{value:08X}" if name in _HEX_FIELDS else value
        for name, value in block.items()
    }


def _value(value: Any) -> str:
    """Write one value of a block in YAML."""
    text = yaml.safe_dump(value, default_flow_style=True, width=1000)
    return text.removesuffix("\n...\n").strip()


def block_text(names: Iterable[str], offers: dict[str, Offer]) -> str:
    """Write the `peripherals` block of the platform file.

    Parameters
    ----------
    names : iterable of str
        The names of the blocks; none gives `peripherals: {}`.
    offers : dict of {str: Offer}
        What is offered.

    Returns
    -------
    str
        The block, ending in a line break, in the order of the names
        (which is the order of the indexes).
    """
    entries = [offers[name] for name in names]
    if not entries:
        return "peripherals: {}\n"
    lines = ["peripherals:"]
    for entry in entries:
        lines.append(f"  {entry.key}:")
        lines += [
            f"    {name}: "
            + (f"0x{value:08X}" if name in _HEX_FIELDS else _value(value))
            for name, value in entry.block.items()
        ]
    return "\n".join(lines) + "\n"
