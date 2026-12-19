"""Sobe o Spike, o OpenOCD e o GDB, e encerra o que subiu."""

import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from riscv_tools.debug_session.clint import covers_boot_rom, write_dtb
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
    """Como a sessão chega ao alvo.

    Attributes
    ----------
    target : str
        `spike`, que é iniciado aqui, ou `remote-bitbang`, um servidor
        JTAG que já escuta.
    ports : Ports
        As portas TCP.
    irlen : int
        Bits do registrador de instrução do TAP.
    spike_bin : str
        O Spike cujo Debug Module fica no endereço 0.
    adapter : Path or None
        Script do OpenOCD de uma placa, no lugar do `remote_bitbang`.
    """

    target: str = SPIKE
    ports: Ports = field(default_factory=Ports)
    irlen: int = DEFAULT_IRLEN
    spike_bin: str = SPIKE
    adapter: Path | None = None

    def __post_init__(self) -> None:
        """Recusa um alvo desconhecido e portas que colidem.

        Raises
        ------
        ValueError
            O alvo não é um de `TARGETS`, ou o GDB e o JTAG, usado sem
            `adapter`, têm a mesma porta.
        """
        if self.target not in TARGETS:
            raise ValueError(f"unknown target {self.target!r}")
        if self.adapter is None and self.ports.jtag == self.ports.gdb:
            raise ValueError(
                f"JTAG and GDB cannot use the same port {self.ports.gdb}"
            )


@dataclass(frozen=True)
class SessionOptions:
    """As escolhas de uma sessão de depuração.

    Attributes
    ----------
    elf : Path
        O programa, compilado com `-g`.
    out_dir : Path
        Onde os scripts e os logs são gravados.
    link : Link
        Como se chega ao alvo.
    semihosting_dir : Path or None
        Pasta dos arquivos do hospedeiro no semihosting; None desliga o
        semihosting.
    load : bool
        Grava o programa no alvo depois de o GDB ligar.
    gdb_scripts : tuple of Path
        Mais scripts do GDB para carregar.
    """

    elf: Path
    out_dir: Path
    link: Link = field(default_factory=Link)
    semihosting_dir: Path | None = None
    load: bool = True
    gdb_scripts: tuple[Path, ...] = ()


@dataclass(frozen=True)
class Scripts:
    """Os arquivos de uma sessão.

    Attributes
    ----------
    openocd : Path
        A configuração do OpenOCD.
    gdb : Path
        Os comandos do GDB.
    """

    openocd: Path
    gdb: Path


def default_spike() -> str:
    """Diz qual Spike é usado para depurar.

    Returns
    -------
    str
        `spike-debug`, a construção com o Debug Module em 0, quando a
        máquina a tem; senão `spike`.
    """
    return "spike-debug" if shutil.which("spike-debug") else SPIKE


def write_scripts(options: SessionOptions, target: DebugTarget) -> Scripts:
    """Grava os arquivos do OpenOCD e do GDB de uma sessão.

    Parameters
    ----------
    options : SessionOptions
        As escolhas da sessão.
    target : DebugTarget
        A plataforma.

    Returns
    -------
    Scripts
        Os arquivos, em `options.out_dir`.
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
    options: SessionOptions,
    target: DebugTarget,
    entry: int,
    dtb: Path | None = None,
) -> list[str]:
    """Monta o comando de um Spike que espera um depurador.

    Parameters
    ----------
    options : SessionOptions
        As escolhas da sessão.
    target : DebugTarget
        A plataforma.
    entry : int
        O endereço de entrada do programa.
    dtb : Path or None, optional
        A árvore de dispositivos com o CLINT; None deixa o Spike sem
        dispositivos.

    Returns
    -------
    list of str
        A linha de comando.
    """
    regions = spike_regions(target.memories)
    memory = ",".join(f"{base:#x}:{size:#x}" for base, size in regions)
    return [
        options.link.spike_bin,
        f"--isa={target.march}",
        f"--priv={target.privileges}",
        f"-m{memory}",
        "--disable-dtb" if dtb is None else f"--dtb={dtb}",
        f"--pc={entry:#x}",
        "--halted",
        f"--rbb-port={options.link.ports.jtag}",
        str(options.elf),
    ]


def _clint_tree(
    options: SessionOptions, target: DebugTarget, entry: int
) -> Path | None:
    """Dá a árvore com o CLINT, ou avisa que o Spike fica sem ele."""
    if target.clint is None:
        return None
    if covers_boot_rom(spike_regions(target.memories)):
        print(
            "debug: warning: Spike puts its boot ROM at 0x1000, where the "
            "platform has memory, so this Spike has no CLINT and timer "
            "interrupts never arrive; use --target remote-bitbang",
            file=sys.stderr,
        )
        return None
    command = spike_debug_command(options, target, entry)
    return write_dtb(
        [command[0], *command[1:4], command[-1]],
        (target.clint.base, target.clint.size),
        options.out_dir,
    )


def elf_entry(elf: Path) -> int:
    """Lê o endereço de entrada de um ELF little-endian.

    Parameters
    ----------
    elf : Path
        O programa.

    Returns
    -------
    int
        O `e_entry` do cabeçalho.

    Raises
    ------
    ValueError
        O arquivo não traz um cabeçalho inteiro de ELF little-endian.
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
    """Diz se um servidor ocupa uma porta TCP do loopback.

    Não se conecta, porque o servidor `remote_bitbang` do Spike atende
    uma conexão só.

    Parameters
    ----------
    port : int
        A porta.

    Returns
    -------
    bool
        Verdadeiro quando a porta não pode ser usada.
    """
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def _tail(log: Path) -> str:
    """Dá as últimas linhas de um log.

    Parameters
    ----------
    log : Path
        O arquivo.

    Returns
    -------
    str
        As últimas linhas.
    """
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-_LOG_TAIL_LINES:])


def _wait_for_port(
    process: subprocess.Popen[bytes], port: int, log: Path, what: str
) -> None:
    """Espera um servidor iniciado escutar na porta dele.

    Parameters
    ----------
    process : subprocess.Popen
        O servidor.
    port : int
        A porta que ele abre.
    log : Path
        Onde ele escreve, mostrado quando falha.
    what : str
        O nome dele, para a mensagem.

    Raises
    ------
    RuntimeError
        O servidor terminou ou não escutou a tempo.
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
    """Encerra um programa que a sessão iniciou.

    Parameters
    ----------
    process : subprocess.Popen
        O programa.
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
    """Inicia o Spike parado, com a saída em `spike.log`.

    Parameters
    ----------
    options : SessionOptions
        As escolhas da sessão.
    target : DebugTarget
        A plataforma.

    Returns
    -------
    subprocess.Popen
        O Spike em execução.
    """
    entry = elf_entry(options.elf)
    dtb = _clint_tree(options, target, entry)
    command = spike_debug_command(options, target, entry, dtb)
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
    """Inicia o OpenOCD, com o log em `openocd.log`.

    A saída padrão fica no terminal, porque é nela que sai o console do
    semihosting.

    Parameters
    ----------
    scripts : Scripts
        Os arquivos da sessão.
    options : SessionOptions
        As escolhas da sessão.

    Returns
    -------
    subprocess.Popen
        O OpenOCD em execução.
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
    """Mantém os servidores de uma sessão no ar.

    Parameters
    ----------
    options : SessionOptions
        As escolhas da sessão.
    target : DebugTarget
        A plataforma.

    Yields
    ------
    tuple of (Scripts, subprocess.Popen)
        Os arquivos da sessão e o OpenOCD em execução, com a porta do
        GDB aberta.

    Raises
    ------
    RuntimeError
        Uma porta está ocupada ou um servidor não subiu.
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
    """Roda o GDB ligado à sessão até ele terminar.

    Parameters
    ----------
    gdb : str
        `riscv32-unknown-elf-gdb` ou `rust-gdb`.
    scripts : Scripts
        Os arquivos da sessão.
    elf : Path
        O programa.
    commands : tuple of str, optional
        Comandos do GDB para rodar depois de ligar; com eles o GDB roda
        em lote e termina no último, senão é interativo.

    Returns
    -------
    int
        O status de saída do GDB.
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
