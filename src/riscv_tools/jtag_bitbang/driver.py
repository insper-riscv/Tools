"""Drive the JTAG pins of a simulated design from a `remote_bitbang`.

A cocotb testbench calls `serve` with the handles of the pins, and
OpenOCD (`riscv-tools debug --target remote-bitbang`) reaches the DTM of
the design. The clock of the design runs apart, so the hart keeps
executing while OpenOCD thinks.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from riscv_tools.jtag_bitbang.protocol import (
    BitbangServer,
    Command,
    Quit,
    Read,
    Reset,
    Write,
)


@dataclass(frozen=True)
class JtagPins:
    """The JTAG handles of a design: each one has a `value`.

    Attributes
    ----------
    tck, tms, tdi : Any
        Inputs of the design.
    tdo : Any
        Output of the design.
    trst_n : Any, optional
        Test reset, active low; None for a design without it.
    """

    tck: Any
    tms: Any
    tdi: Any
    tdo: Any
    trst_n: Any = None


def _level(pin: Any) -> int:
    """Read the level of an output of the design.

    Parameters
    ----------
    pin : Any
        The handle.

    Returns
    -------
    int
        0 or 1; an undefined or floating level, as before the reset of
        the TAP, reads as 0.
    """
    try:
        return int(pin.value)
    except ValueError:
        return 0


def apply(pins: JtagPins, command: Command, replies: list[int]) -> bool:
    """Move the pins as one command says.

    Parameters
    ----------
    pins : JtagPins
        The handles.
    command : Command
        What the host asked. The system reset (`srst`) is not a pin of
        the TAP and is ignored: the debug module resets the design.
    replies : list of int
        Gets the level of TDO of a `Read`.

    Returns
    -------
    bool
        True when the command changed an input, so simulated time has to
        pass for the design to see it.
    """
    if isinstance(command, Write):
        pins.tms.value = command.tms
        pins.tdi.value = command.tdi
        pins.tck.value = command.tck
        return True
    if isinstance(command, Read):
        replies.append(_level(pins.tdo))
        return False
    if isinstance(command, Reset) and pins.trst_n is not None:
        pins.trst_n.value = int(not command.trst)
        return True
    return False


async def _run_batch(
    server: BitbangServer,
    pins: JtagPins,
    commands: list[Command],
    wait: Callable[[], Awaitable[object]],
) -> None:
    """Apply what arrived at once and answer the reads.

    Parameters
    ----------
    server : BitbangServer
        The server.
    pins : JtagPins
        The handles of the design.
    commands : list of Command
        The commands, in order.
    wait : Callable
        Gives the awaitable of half a TCK period.
    """
    replies: list[int] = []
    for command in commands:
        if command == Quit():
            break
        if apply(pins, command, replies):
            await wait()
    server.reply(replies)
    if Quit() in commands:
        server.close()


async def serve(
    server: BitbangServer,
    pins: JtagPins,
    wait: Callable[[], Awaitable[object]],
) -> None:
    """Serve one OpenOCD until it quits.

    Parameters
    ----------
    server : BitbangServer
        The listening server.
    pins : JtagPins
        The handles of the design.
    wait : Callable
        Gives the awaitable that lets half a TCK period pass, such as
        `lambda: Timer(50, unit="ns")`. It is also awaited while there
        is nothing to do, so the design keeps running.
    """
    while not server.closed:
        commands = server.poll()
        if commands:
            await _run_batch(server, pins, commands, wait)
        else:
            await wait()
