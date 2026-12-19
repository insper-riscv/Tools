"""Start Spike, OpenOCD and GDB, and stop what was started."""

import shutil
import signal
import socket
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from riscv_tools.debug_session.scripts import (
    DEFAULT_IRLEN,
    Ports,
    gdb_commands,
    openocd_config,
)
from riscv_tools.debug_session.target import DebugTarget, spike_regions
from riscv_tools.process import (
    NO_LIMIT,
    allow_only,
    clean_environment,
    run_tool,
    start_tool,
)

SPIKE = "spike"
REMOTE_BITBANG = "remote-bitbang"
TARGETS = (SPIKE, REMOTE_BITBANG)
#: Segundos para o OpenOCD examinar o alvo e abrir a porta do GDB.
STARTUP_TIMEOUT_S = 60.0
_POLL_S = 0.1
_LOG_TAIL_LINES = 20


@dataclass(frozen=True)
class Link:
    """How the session reaches the target.

    Attributes
    ----------
    target : str
        `spike`, which is started here, or `remote-bitbang`, a JTAG
        server that is already listening.
    ports : Ports
        The TCP ports.
    irlen : int
        Bits of the instruction register of the TAP.
    spike_bin : str
        The Spike whose debug module is at the address 0.
    adapter : Path or None
        An OpenOCD script of a board, in place of `remote_bitbang`.
    """

    target: str = SPIKE
    ports: Ports = field(default_factory=Ports)
    irlen: int = DEFAULT_IRLEN
    spike_bin: str = SPIKE
    adapter: Path | None = None


@dataclass(frozen=True)
class SessionOptions:
    """The choices of one debug session.

    Attributes
    ----------
    elf : Path
        The program, built with `-g`.
    out_dir : Path
        Where the scripts and the logs are written.
    link : Link
        How the target is reached.
    semihosting_dir : Path or None
        The folder of the host files of semihosting; None turns
        semihosting off.
    load : bool
        Write the program into the target after GDB attaches.
    gdb_scripts : tuple of Path
        More GDB scripts to source.
    """

    elf: Path
    out_dir: Path
    link: Link = field(default_factory=Link)
    semihosting_dir: Path | None = None
    load: bool = True
    gdb_scripts: tuple[Path, ...] = ()


@dataclass(frozen=True)
class Scripts:
    """The files of a session.

    Attributes
    ----------
    openocd : Path
        The OpenOCD configuration.
    gdb : Path
        The GDB commands.
    """

    openocd: Path
    gdb: Path


def default_spike() -> str:
    """Name the Spike used to debug.

    Returns
    -------
    str
        `spike-debug`, the build with the debug module at 0, when the
        machine has one, else `spike`.
    """
    return "spike-debug" if shutil.which("spike-debug") else SPIKE


def write_scripts(options: SessionOptions, target: DebugTarget) -> Scripts:
    """Write the OpenOCD and GDB files of a session.

    Parameters
    ----------
    options : SessionOptions
        The choices of the session.
    target : DebugTarget
        The platform.

    Returns
    -------
    Scripts
        The files, under `options.out_dir`.
    """
    options.out_dir.mkdir(parents=True, exist_ok=True)
    scripts = Scripts(
        options.out_dir / "openocd.cfg", options.out_dir / "gdbinit"
    )
    scripts.openocd.write_text(
        openocd_config(
            options.link.ports,
            options.link.irlen,
            options.semihosting_dir,
            options.link.adapter,
        ),
        encoding="utf-8",
    )
    scripts.gdb.write_text(
        gdb_commands(
            target, options.link.ports, options.load, options.gdb_scripts
        ),
        encoding="utf-8",
    )
    return scripts


def spike_debug_command(
    options: SessionOptions, target: DebugTarget, entry: int
) -> list[str]:
    """Build the command of a Spike that waits for a debugger.

    Parameters
    ----------
    options : SessionOptions
        The choices of the session.
    target : DebugTarget
        The platform.
    entry : int
        The entry address of the program.

    Returns
    -------
    list of str
        The command line.
    """
    regions = spike_regions(target.memories)
    memory = ",".join(f"{base:#x}:{size:#x}" for base, size in regions)
    return [
        options.link.spike_bin,
        f"--isa={target.march}",
        f"--priv={target.privileges}",
        f"-m{memory}",
        "--disable-dtb",
        f"--pc={entry:#x}",
        "--halted",
        f"--rbb-port={options.link.ports.jtag}",
        str(options.elf),
    ]


def elf_entry(elf: Path) -> int:
    """Read the entry address of a little-endian ELF.

    Parameters
    ----------
    elf : Path
        The program.

    Returns
    -------
    int
        The `e_entry` of the header.

    Raises
    ------
    ValueError
        The file is not a whole little-endian ELF header.
    """
    with elf.open("rb") as file:
        header = file.read(32)
    known = header[4:5] in (b"\x01", b"\x02") and header[5:6] == b"\x01"
    if header[:4] != b"\x7fELF" or not known:
        raise ValueError(f"{elf} is not a little-endian ELF")
    # e_entry começa no byte 24 e tem 4 bytes no ELF32, 8 no ELF64.
    width = 8 if header[4:5] == b"\x02" else 4
    if len(header) < 24 + width:
        raise ValueError(f"{elf} is truncated")
    return int.from_bytes(header[24 : 24 + width], "little")


def port_in_use(port: int) -> bool:
    """Say whether a server holds a TCP port of the loopback.

    It does not connect, because the `remote_bitbang` server of Spike
    serves one connection only.

    Parameters
    ----------
    port : int
        The port.

    Returns
    -------
    bool
        True when the port cannot be bound.
    """
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def _tail(log: Path) -> str:
    """Give the last lines of a log.

    Parameters
    ----------
    log : Path
        The file.

    Returns
    -------
    str
        Its last lines.
    """
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-_LOG_TAIL_LINES:])


def _wait_for_port(
    process: subprocess.Popen[bytes], port: int, log: Path, what: str
) -> None:
    """Wait until a server that was started listens on its port.

    Parameters
    ----------
    process : subprocess.Popen
        The server.
    port : int
        The port it opens.
    log : Path
        Where it writes, shown when it fails.
    what : str
        Its name, for the message.

    Raises
    ------
    RuntimeError
        The server ended or did not listen in time.
    """
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        if port_in_use(port):
            return
        time.sleep(_POLL_S)
    raise RuntimeError(f"{what} did not start; {log}:\n{_tail(log)}")


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Stop one program that the session started.

    Parameters
    ----------
    process : subprocess.Popen
        The program.
    """
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _start_spike(
    options: SessionOptions, target: DebugTarget
) -> subprocess.Popen[bytes]:
    """Start Spike halted, its output in `spike.log`.

    Parameters
    ----------
    options : SessionOptions
        The choices of the session.
    target : DebugTarget
        The platform.

    Returns
    -------
    subprocess.Popen
        The running Spike.
    """
    command = spike_debug_command(options, target, elf_entry(options.elf))
    log = options.out_dir / "spike.log"
    with log.open("wb") as out:
        return start_tool(
            command,
            allowed=allow_only(options.link.spike_bin),
            stdout=out,
            stderr=subprocess.STDOUT,
            # Fora do grupo do terminal, o Ctrl-C não o derruba.
            start_new_session=True,
        )


def _start_openocd(
    scripts: Scripts, options: SessionOptions
) -> subprocess.Popen[bytes]:
    """Start OpenOCD, its log in `openocd.log`.

    The standard output stays on the terminal: it is where the console
    of semihosting comes out.

    Parameters
    ----------
    scripts : Scripts
        The files of the session.
    options : SessionOptions
        The choices of the session.

    Returns
    -------
    subprocess.Popen
        The running OpenOCD.
    """
    with (options.out_dir / "openocd.log").open("wb") as log:
        return start_tool(
            ["openocd", "-f", scripts.openocd],
            allowed=("openocd",),
            stderr=log,
            start_new_session=True,
        )


@contextmanager
def running(
    options: SessionOptions, target: DebugTarget
) -> Generator[tuple[Scripts, subprocess.Popen[bytes]]]:
    """Keep the servers of a session running.

    Parameters
    ----------
    options : SessionOptions
        The choices of the session.
    target : DebugTarget
        The platform.

    Yields
    ------
    tuple of (Scripts, subprocess.Popen)
        The files of the session and the running OpenOCD, with the GDB
        port open.

    Raises
    ------
    RuntimeError
        A port is already taken, or a server did not start.
    """
    scripts = write_scripts(options, target)
    spike = options.link.target == SPIKE and options.link.adapter is None
    needed = [
        options.link.ports.gdb,
        *([options.link.ports.jtag] if spike else []),
    ]
    # Um servidor alheio na porta passaria pelo que esta sessão sobe.
    for port in needed:
        if port_in_use(port):
            raise RuntimeError(f"the port {port} is already in use")
    started: list[subprocess.Popen[bytes]] = []
    try:
        if spike:
            started.append(_start_spike(options, target))
            _wait_for_port(
                started[-1],
                options.link.ports.jtag,
                options.out_dir / "spike.log",
                "Spike",
            )
        openocd = _start_openocd(scripts, options)
        started.append(openocd)
        _wait_for_port(
            openocd,
            options.link.ports.gdb,
            options.out_dir / "openocd.log",
            "OpenOCD (the debug module of the target must answer)",
        )
        yield scripts, openocd
    finally:
        for process in reversed(started):
            _stop(process)


def run_gdb(
    gdb: str, scripts: Scripts, elf: Path, commands: tuple[str, ...] = ()
) -> int:
    """Run GDB attached to the session until it ends.

    Parameters
    ----------
    gdb : str
        `riscv32-unknown-elf-gdb` or `rust-gdb`.
    scripts : Scripts
        The files of the session.
    elf : Path
        The program.
    commands : tuple of str, optional
        GDB commands to run after attaching; with them GDB runs in batch
        and ends after the last one, else it is interactive.

    Returns
    -------
    int
        The exit status of GDB.
    """
    batch = ["-batch"] if commands else []
    for command in commands:
        batch += ["-ex", command]
    env = clean_environment()
    env.setdefault("RUST_GDB", "riscv32-unknown-elf-gdb")
    # O Ctrl-C para o programa no alvo, não a sessão.
    previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        done = run_tool(
            [gdb, "-q", "-x", scripts.gdb, *batch, elf],
            allowed=allow_only(gdb),
            timeout=NO_LIMIT,
            env=env,
        )
    finally:
        signal.signal(signal.SIGINT, previous)
    return done.returncode
