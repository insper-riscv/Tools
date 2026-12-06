"""Say what each signal of a board is wired to.

A signal of an expansion header is free for a peripheral to take; the
others belong to a component of the board. Both answers come from the
`board.yaml`: the headers are the roles of `io` marked `bidirectional`,
and the components are the other roles, the memories, the video output,
the buses, the console and the clocks.
"""

from collections.abc import Iterator
from dataclasses import dataclass

from riscv_tools.board_schema.model import Board, Pin
from riscv_tools.board_schema.pins import expand_group, role_signals


@dataclass(frozen=True)
class PinUse:
    """What a signal of the pins file is wired to.

    Parameters
    ----------
    header : str or None
        The expansion role of `io` that holds it (`gpio`, `hsmc`).
    index : int or None
        Its number in the header role, as the GPIO blocks count.
    component : str or None
        The component of the board that owns it (`leds`, `serial`,
        `sdram`); None for a signal of a header or of no use.
    """

    header: str | None = None
    index: int | None = None
    component: str | None = None

    @property
    def free(self) -> bool:
        """True for a signal of an expansion header."""
        return self.header is not None


def _headers(board: Board) -> dict[str, tuple[str, int]]:
    """Give the role and the number of each signal of a header."""
    return {
        signal: (name, index)
        for name, role in board.io.items()
        if role.bidirectional
        for index, signal in enumerate(role_signals(role))
    }


def _listed(board: Board) -> Iterator[tuple[str, list[str]]]:
    """List the components that name their signals one by one."""
    for name, role in board.io.items():
        if not role.bidirectional:
            yield name, role_signals(role)
    for name, copies in board.buses.items():
        for copy in copies:
            for _, spec in copy.pins:
                yield name, expand_group(spec)
    yield "console", list(board.console.uart)
    yield "clock", [c.signal for c in board.clocks.inputs]
    yield "reset", expand_group(board.clocks.reset_signal)


def _prefixed(board: Board) -> list[tuple[str, str]]:
    """List the components that own every signal of a prefix."""
    found = [
        (f"{prefix}_", name)
        for name, memory in board.memories.items()
        for prefix in memory.signals
    ]
    if board.video is not None:
        found.append((f"{board.video.signals}_", "video"))
    return found


def pin_uses(board: Board, pins: list[Pin]) -> dict[str, PinUse]:
    """Say what each signal of the pins file is wired to.

    Parameters
    ----------
    board : Board
        The board.
    pins : list of Pin
        The signals of its pins file.

    Returns
    -------
    dict of {str: PinUse}
        By signal name, in file order.
    """
    headers = _headers(board)
    owners: dict[str, str] = {}
    for component, signals in _listed(board):
        for signal in signals:
            owners.setdefault(signal, component)
    prefixes = _prefixed(board)
    found: dict[str, PinUse] = {}
    for pin in pins:
        if pin.name in headers:
            found[pin.name] = PinUse(*headers[pin.name])
            continue
        component = owners.get(pin.name) or next(
            (name for start, name in prefixes if pin.name.startswith(start)),
            None,
        )
        found[pin.name] = PinUse(component=component)
    return found
