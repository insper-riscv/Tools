"""The `remote_bitbang` protocol of OpenOCD, the server side.

OpenOCD drives the JTAG pins one character at a time over TCP. This
module decodes the characters and holds the socket; who moves the pins
(a cocotb testbench, a model in Python) is left to the caller.
"""

import socket
from dataclasses import dataclass
from typing import Self

_CHUNK = 4096
# Segundos para o OpenOCD receber as respostas.
_SEND_TIMEOUT = 10.0


@dataclass(frozen=True)
class Write:
    """Set the three pins that the host drives.

    Attributes
    ----------
    tck, tms, tdi : int
        The levels, 0 or 1.
    """

    tck: int
    tms: int
    tdi: int


@dataclass(frozen=True)
class Read:
    """Ask for the level of TDO."""


@dataclass(frozen=True)
class Reset:
    """Set the reset lines.

    Attributes
    ----------
    trst, srst : bool
        True while the line is asserted.
    """

    trst: bool
    srst: bool


@dataclass(frozen=True)
class Quit:
    """The host closes the connection."""


Command = Write | Read | Reset | Quit

_COMMANDS: dict[str, Command] = {
    **{str(n): Write(n >> 2 & 1, n >> 1 & 1, n & 1) for n in range(8)},
    "R": Read(),
    "r": Reset(trst=False, srst=False),
    "s": Reset(trst=False, srst=True),
    "t": Reset(trst=True, srst=False),
    "u": Reset(trst=True, srst=True),
    "Q": Quit(),
}


def decode(data: bytes) -> list[Command]:
    """Turn what the host sent into commands.

    Parameters
    ----------
    data : bytes
        The characters. The ones that do not move a JTAG pin, such as
        the LED (`B`, `b`), the pauses (`Z`, `z`) and the SWD ones, are
        dropped.

    Returns
    -------
    list of Command
        The commands, in order.
    """
    found = (_COMMANDS.get(chr(byte)) for byte in data)
    return [command for command in found if command is not None]


class BitbangServer:
    """A `remote_bitbang` server on the loopback, for one OpenOCD.

    Parameters
    ----------
    port : int
        The TCP port; 0 takes a free one (see `port`).

    Attributes
    ----------
    port : int
        The port in use.
    closed : bool
        True after the host disconnected.
    """

    def __init__(self, port: int) -> None:
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Só o OpenOCD da mesma máquina move os pinos.
        self._listener.bind(("127.0.0.1", port))
        self._listener.listen(1)
        self._listener.setblocking(False)
        self._client: socket.socket | None = None
        self.port = int(self._listener.getsockname()[1])
        self.closed = False

    def __enter__(self) -> Self:
        """Give the server.

        Returns
        -------
        BitbangServer
            Itself.
        """
        return self

    def __exit__(self, *_: object) -> None:
        """Close both sockets."""
        self.close()

    def close(self) -> None:
        """Close the connection and stop listening."""
        if self._client is not None:
            self._client.close()
        self._listener.close()
        self.closed = True

    def poll(self) -> list[Command]:
        """Take what arrived, without waiting.

        Returns
        -------
        list of Command
            The commands; empty while there is nothing to do.
        """
        if self.closed:
            return []
        try:
            if self._client is None:
                self._client, _ = self._listener.accept()
                self._client.setblocking(False)
            data = self._client.recv(_CHUNK)
        except BlockingIOError:
            return []
        except ConnectionError:
            data = b""
        if not data:
            self.close()
            return [Quit()]
        return decode(data)

    def reply(self, bits: list[int]) -> None:
        """Send the levels of TDO that were asked for.

        Parameters
        ----------
        bits : list of int
            One 0 or 1 for each `Read`, in order.
        """
        if bits and self._client is not None and not self.closed:
            answer = "".join("1" if bit else "0" for bit in bits)
            # A leitura não bloqueia; o envio espera o outro lado.
            self._client.settimeout(_SEND_TIMEOUT)
            try:
                self._client.sendall(answer.encode("ascii"))
                self._client.setblocking(False)
            except (ConnectionError, TimeoutError):
                self.close()
