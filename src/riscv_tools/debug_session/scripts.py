"""Escreve a configuração do OpenOCD e os comandos do GDB."""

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
    """As portas TCP de uma sessão, as duas no loopback.

    Attributes
    ----------
    jtag : int
        Porta do servidor `remote_bitbang` (o Spike ou o JTAG
        simulado).
    gdb : int
        Porta em que o OpenOCD espera o GDB.
    """

    jtag: int = 9824
    gdb: int = 3333

    def __post_init__(self) -> None:
        """Recusa uma porta em que nenhum servidor é alcançado.

        Raises
        ------
        ValueError
            Uma porta está fora de 1 a 65535.
        """
        for port in (self.jtag, self.gdb):
            if not 1 <= port <= _LAST_PORT:
                raise ValueError(f"port {port} is out of 1 to {_LAST_PORT}")


def _tcl_word(path: Path) -> str:
    """Escreve um caminho como uma só palavra de Tcl.

    Parameters
    ----------
    path : Path
        O caminho.

    Returns
    -------
    str
        O caminho entre chaves.

    Raises
    ------
    ValueError
        O caminho tem um caractere que as chaves não protegem.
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
    """Escreve a configuração do OpenOCD de uma sessão.

    Parameters
    ----------
    ports : Ports
        As portas da sessão.
    irlen : int, optional
        Bits do registrador de instrução do TAP.
    semihosting_dir : Path, optional
        Pasta do hospedeiro de onde partem os caminhos relativos do
        semihosting; None deixa o semihosting desligado.
    adapter : Path, optional
        Script do OpenOCD que define o adaptador (uma placa), no lugar
        do `remote_bitbang`.

    Returns
    -------
    str
        A configuração. O alvo fica parado.

    Raises
    ------
    ValueError
        `irlen` é menor que 1 ou um caminho não cabe no script.
    """
    if irlen < 1:
        raise ValueError(f"irlen {irlen} must be at least 1")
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
    """Escreve o comando `source` de um script.

    Parameters
    ----------
    path : Path
        O script. O `source` toma o resto da linha como nome, então
        espaços não precisam de aspas.

    Returns
    -------
    str
        O comando.

    Raises
    ------
    ValueError
        O caminho quebraria a linha.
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
    """Escreve os comandos do GDB que se ligam à sessão.

    Parameters
    ----------
    target : DebugTarget
        A plataforma, cujo mapa vira as regiões `mem` do GDB.
    ports : Ports
        As portas da sessão.
    load : bool, optional
        Grava o programa no alvo depois de ligar.
    extra : tuple of Path, optional
        Mais scripts do GDB, como o `gdbinit` do cache de bibliotecas.

    Returns
    -------
    str
        Os comandos, para `gdb -x`.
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
