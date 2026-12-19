"""Write the OpenOCD configuration and the GDB commands of a session."""

from dataclasses import dataclass
from pathlib import Path

from riscv_tools.debug_session.target import DebugTarget

#: Bits do registrador de instrução do DTM, da especificação de debug.
DEFAULT_IRLEN = 5
_LOOPBACK = "127.0.0.1"
_LAST_PORT = 65535
# No `gdb -x`, uma linha nova começaria outro comando.
_GDB_UNSAFE = frozenset("\n\r\0")
# Caracteres que mudariam o sentido de um valor dentro de um script Tcl.
_TCL_UNSAFE = frozenset("{}\n\r\0\\")


@dataclass(frozen=True)
class Ports:
    """The TCP ports of a session, both on the loopback.

    Attributes
    ----------
    jtag : int
        The port of the `remote_bitbang` server (Spike or the simulated
        JTAG).
    gdb : int
        The port where OpenOCD waits for GDB.
    """

    jtag: int = 9824
    gdb: int = 3333

    def __post_init__(self) -> None:
        """Refuse a port that no server can be reached on.

        Raises
        ------
        ValueError
            A port is out of 1 to 65535.
        """
        for port in (self.jtag, self.gdb):
            if not 1 <= port <= _LAST_PORT:
                raise ValueError(f"port {port} is out of 1 to {_LAST_PORT}")


def _tcl_word(path: Path) -> str:
    """Quote a path as one Tcl word.

    Parameters
    ----------
    path : Path
        The path.

    Returns
    -------
    str
        The path between braces.

    Raises
    ------
    ValueError
        The path has a character that braces cannot quote.
    """
    text = str(path)
    if _TCL_UNSAFE & set(text):
        raise ValueError(f"{text!r} cannot be written in an OpenOCD script")
    return f"{{{text}}}"


def openocd_config(
    ports: Ports,
    irlen: int = DEFAULT_IRLEN,
    semihosting_dir: Path | None = None,
    adapter: Path | None = None,
) -> str:
    """Write the OpenOCD configuration of a session.

    Parameters
    ----------
    ports : Ports
        The ports of the session.
    irlen : int, optional
        Bits of the instruction register of the TAP.
    semihosting_dir : Path, optional
        The folder of the host that relative semihosting paths start
        from; None leaves semihosting off.
    adapter : Path, optional
        An OpenOCD script that sets the adapter (a board), in place of
        `remote_bitbang`.

    Returns
    -------
    str
        The configuration. The target is left halted.
    """
    if adapter is None:
        interface = [
            "adapter driver remote_bitbang",
            f"remote_bitbang host {_LOOPBACK}",
            f"remote_bitbang port {ports.jtag}",
            "transport select jtag",
        ]
    else:
        interface = [f"source {_tcl_word(adapter)}"]
    lines = [
        *interface,
        f"jtag newtap riscv cpu -irlen {irlen}",
        "target create riscv.cpu riscv -tap riscv.cpu",
        # Só o GDB local fala com o OpenOCD; sem telnet nem Tcl.
        f"bindto {_LOOPBACK}",
        f"gdb port {ports.gdb}",
        "tcl port disabled",
        "telnet port disabled",
        "init",
        "halt",
    ]
    if semihosting_dir is not None:
        lines += [
            "arm semihosting enable",
            f"arm semihosting_basedir {_tcl_word(semihosting_dir)}",
        ]
    return "\n".join(lines) + "\n"


def _gdb_source(path: Path) -> str:
    """Write the `source` command of a script.

    Parameters
    ----------
    path : Path
        The script. `source` takes the rest of the line as its name, so
        spaces need no quoting.

    Returns
    -------
    str
        The command.

    Raises
    ------
    ValueError
        The path would break the line.
    """
    text = str(path)
    if _GDB_UNSAFE & set(text):
        raise ValueError(f"{text!r} cannot be written in a GDB script")
    return f"source {text}"


def gdb_commands(
    target: DebugTarget,
    ports: Ports,
    load: bool = True,
    extra: tuple[Path, ...] = (),
) -> str:
    """Write the GDB commands that attach to the session.

    Parameters
    ----------
    target : DebugTarget
        The platform, whose map becomes the `mem` regions of GDB.
    ports : Ports
        The ports of the session.
    load : bool, optional
        Write the program into the target after attaching.
    extra : tuple of Path, optional
        More GDB scripts, such as the `gdbinit` of the library cache.

    Returns
    -------
    str
        The commands, for `gdb -x`.
    """
    lines = ["set confirm off", "set remotetimeout 60"]
    lines += [f"mem {r.base:#x} {r.end:#x} rw" for r in target.memories]
    # Um registrador de periférico só aceita a palavra inteira.
    lines += [f"mem {r.base:#x} {r.end:#x} rw 32" for r in target.peripherals]
    lines += [_gdb_source(path) for path in extra]
    lines.append(f"target extended-remote {_LOOPBACK}:{ports.gdb}")
    if load:
        lines.append("load")
    return "\n".join(lines) + "\n"
