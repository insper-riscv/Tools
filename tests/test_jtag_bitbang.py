"""The simulated JTAG: the protocol, the pins and a real OpenOCD."""

import asyncio
import shutil
import socket
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import override

import pytest
from support import check, check_equal, check_in

from riscv_tools import jtag_bitbang
from riscv_tools.jtag_bitbang import BitbangServer, JtagPins, Read, Write
from riscv_tools.process import start_tool

IDCODE = 0x1234_5677
_IRLEN = 5
# Próximo estado do TAP para TMS 0 e 1 (IEEE 1149.1).
_NEXT = {
    "reset": ("idle", "reset"),
    "idle": ("idle", "dr"),
    "dr": ("capture_dr", "ir"),
    "capture_dr": ("shift_dr", "exit1_dr"),
    "shift_dr": ("shift_dr", "exit1_dr"),
    "exit1_dr": ("pause_dr", "update_dr"),
    "pause_dr": ("pause_dr", "exit2_dr"),
    "exit2_dr": ("shift_dr", "update_dr"),
    "update_dr": ("idle", "dr"),
    "ir": ("capture_ir", "reset"),
    "capture_ir": ("shift_ir", "exit1_ir"),
    "shift_ir": ("shift_ir", "exit1_ir"),
    "exit1_ir": ("pause_ir", "update_ir"),
    "pause_ir": ("pause_ir", "exit2_ir"),
    "exit2_ir": ("shift_ir", "update_ir"),
    "update_ir": ("idle", "dr"),
}


def _level() -> SimpleNamespace:
    """Give a pin with a `value`, as a cocotb handle has."""
    return SimpleNamespace(value=0)


def _pins() -> JtagPins:
    """Give the pins of a design with TRST."""
    return JtagPins(_level(), _level(), _level(), _level(), _level())


@dataclass
class _Tap:
    """A TAP with IDCODE and BYPASS, clocked by the `tck` pin."""

    pins: JtagPins = field(default_factory=_pins)
    state: str = "reset"
    ir: int = 1
    shift: int = 0
    size: int = 1
    last_tck: int = 0

    def step(self) -> None:
        """Follow a rising edge of TCK."""
        tck = self.pins.tck.value
        rising = tck and not self.last_tck
        self.last_tck = tck
        if not rising:
            return
        if self.state.startswith("shift"):
            self.shift >>= 1
            self.shift |= self.pins.tdi.value << (self.size - 1)
        self.state = _NEXT[self.state][self.pins.tms.value]
        self._enter()
        self.pins.tdo.value = self.shift & 1

    def _enter(self) -> None:
        """Do what the new state does."""
        if self.state == "reset":
            self.ir = 1
        elif self.state == "capture_ir":
            self.shift, self.size = 1, _IRLEN
        elif self.state == "update_ir":
            self.ir = self.shift
        elif self.state == "capture_dr":
            self.shift, self.size = (IDCODE, 32) if self.ir == 1 else (0, 1)


def test_the_characters_become_pin_commands() -> None:
    """The digit carries TCK, TMS and TDI; the LED is dropped."""
    check_equal(jtag_bitbang.decode(b"B5Rb"), [Write(1, 0, 1), Read()])
    check_equal(
        jtag_bitbang.decode(b"tQ"),
        [
            jtag_bitbang.Reset(trst=True, srst=False),
            jtag_bitbang.Quit(),
        ],
    )


def test_the_commands_move_the_pins() -> None:
    """A write sets inputs, a read samples TDO, TRST is active low."""
    tap = _Tap()
    replies: list[int] = []
    check(jtag_bitbang.apply(tap.pins, Write(1, 0, 1), replies))
    check_equal((tap.pins.tck.value, tap.pins.tdi.value), (1, 1))
    tap.pins.tdo.value = 1
    check(not jtag_bitbang.apply(tap.pins, Read(), replies))
    check_equal(replies, [1])
    reset = jtag_bitbang.Reset(trst=True, srst=False)
    check(jtag_bitbang.apply(tap.pins, reset, replies))
    check_equal(tap.pins.trst_n.value, 0)
    no_trst = JtagPins(_level(), _level(), _level(), _level())
    check(not jtag_bitbang.apply(no_trst, reset, replies))


def _serve(server: BitbangServer, tap: _Tap) -> None:
    """Serve one host, stepping the TAP as the time of a simulation."""

    async def wait() -> None:
        tap.step()
        await asyncio.sleep(0)

    asyncio.run(
        asyncio.wait_for(jtag_bitbang.serve(server, tap.pins, wait), 60)
    )


def test_the_server_answers_a_host_until_it_quits() -> None:
    """The levels of TDO come back in order and `Q` ends the service."""
    tap = _Tap()
    tap.pins.tdo.value = 1
    with BitbangServer(0) as server, socket.socket() as host:
        host.connect(("127.0.0.1", server.port))
        host.sendall(b"RRQ")
        _serve(server, tap)
        check_equal(host.recv(16), b"11")
        check(server.closed)


def test_a_host_that_hangs_up_ends_the_service() -> None:
    """A closed connection counts as `Q`."""
    tap = _Tap()
    with BitbangServer(0) as server:
        with socket.socket() as host:
            host.connect(("127.0.0.1", server.port))
        _serve(server, tap)
        check(server.closed)


@pytest.mark.skipif(
    shutil.which("openocd") is None, reason="needs openocd on PATH"
)
def test_openocd_reads_the_idcode_of_the_model(tmp_path: Path) -> None:
    """A real OpenOCD reaches the pins through the server."""
    tap = _Tap()
    with BitbangServer(0) as server:
        script = tmp_path / "scan.cfg"
        script.write_text(
            "adapter driver remote_bitbang\n"
            "remote_bitbang host 127.0.0.1\n"
            f"remote_bitbang port {server.port}\n"
            "transport select jtag\n"
            f"jtag newtap riscv cpu -irlen {_IRLEN} "
            f"-expected-id {IDCODE:#x}\n"
            "gdb port disabled\ntcl port disabled\ntelnet port disabled\n"
            "init\nshutdown\n",
            encoding="utf-8",
        )
        log = tmp_path / "openocd.log"
        with (
            log.open("wb") as out,
            start_tool(
                ["openocd", "-f", script],
                allowed=("openocd",),
                stdout=out,
                stderr=subprocess.STDOUT,
            ) as openocd,
        ):
            try:
                _serve(server, tap)
                openocd.wait(timeout=30)
            finally:
                openocd.kill()
    text = log.read_text(encoding="utf-8")
    check_in(f"tap/device found: {IDCODE:#010x}", text, text)


def test_nothing_runs_after_the_host_quits() -> None:
    """O que vem depois do `Q` no mesmo pacote é descartado."""
    tap = _Tap()
    with BitbangServer(0) as server, socket.socket() as host:
        host.connect(("127.0.0.1", server.port))
        host.sendall(b"Q7")
        _serve(server, tap)
    check_equal((tap.pins.tck.value, tap.pins.tdi.value), (0, 0))


def test_an_undefined_tdo_reads_as_zero() -> None:
    """Antes do reset do TAP a simulação dá `U` em `TDO`."""
    pins = _pins()
    pins.tdo.value = "U"
    replies: list[int] = []
    jtag_bitbang.apply(pins, Read(), replies)
    check_equal(replies, [0])


class _QuietServer(BitbangServer):
    """Um servidor sem hospedeiro que fecha após `polls` consultas."""

    def __init__(self, polls: int) -> None:
        super().__init__(0)
        self.polls = polls

    @override
    def poll(self) -> list[jtag_bitbang.Command]:
        self.polls -= 1
        if not self.polls:
            self.close()
        return []


def test_an_idle_host_is_polled_at_the_longer_wait() -> None:
    """Depois de 64 consultas vazias, a espera longa toma o lugar."""
    waits: list[str] = []

    async def short() -> None:
        waits.append("short")

    async def long() -> None:
        waits.append("long")

    with _QuietServer(70) as server:
        asyncio.run(jtag_bitbang.serve(server, _pins(), short, long))
    check_equal(waits, ["short"] * 64 + ["long"] * 6)


def test_a_refused_port_closes_the_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Um `bind` que falha não deixa o socket aberto."""
    made: list[socket.socket] = []
    real = socket.socket

    class Recorded(real):
        """Um socket que fica na lista."""

        def __init__(self) -> None:
            super().__init__()
            made.append(self)

    with real() as other:
        other.bind(("127.0.0.1", 0))
        other.listen(1)
        monkeypatch.setattr(socket, "socket", Recorded)
        with pytest.raises(OSError, match="in use"):
            BitbangServer(other.getsockname()[1])
    check_equal([item.fileno() for item in made], [-1])
