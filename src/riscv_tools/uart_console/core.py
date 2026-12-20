"""O lado do host do console do programa: a JTAG UART da plataforma.

Um programa imprime por uma UART cuja outra ponta é uma instância de
Virtual JTAG (veja docs/EXTERNAL_BUS.md do Memory). Este módulo a varre
e entrega os bytes a um callback conforme chegam, enquanto o programa
roda. É só mecanismo, sem política.
"""

import contextlib
import subprocess
import threading
from collections.abc import Callable
from typing import IO, TextIO

from riscv_tools.jtag import JtagLink
from riscv_tools.jtag.link import TCL_DIR
from riscv_tools.proc import stop_process
from riscv_tools.process import start_tool

BYTES_PREFIX = "BYTES="
_STDERR_WAIT_S = 5.0


def decode_line(line: str) -> bytes | None:
    """Decodifica uma linha da saída do script.

    Parameters
    ----------
    line : str
        Uma linha que o script imprimiu.

    Returns
    -------
    bytes or None
        Os bytes decodificados de uma linha ``BYTES=<dígitos hex>``,
        senão None.
    """
    line = line.strip()
    if not line.startswith(BYTES_PREFIX):
        return None
    return bytes.fromhex(line[len(BYTES_PREFIX) :])


def _pipe(stream: IO[str] | None) -> IO[str]:
    """Devolve um pipe que se pediu ao Popen para criar.

    Parameters
    ----------
    stream : IO of str or None
        O atributo `stdin` ou `stdout` do processo.

    Returns
    -------
    IO of str
        O mesmo stream.

    Raises
    ------
    RuntimeError
        O processo não tem esse pipe.
    """
    if stream is None:
        raise RuntimeError("the uart_console process has no such pipe")
    return stream


def _forward_typed(source: TextIO, stdin: IO[str]) -> None:
    """Passa ao script cada linha digitada como hex dos bytes."""
    try:
        for line in source:
            stdin.write(line.encode().hex() + "\n")
            stdin.flush()
    except BrokenPipeError, ValueError:
        return
    finally:
        with contextlib.suppress(BrokenPipeError, ValueError):
            stdin.close()


def _drain(source: IO[str] | None, chunks: list[str]) -> None:
    """Continua lendo o stderr, para um pipe cheio nunca bloquear."""
    if source is not None:
        with contextlib.suppress(OSError, ValueError):
            chunks.append(source.read())


def _deliver(
    lines: IO[str], on_bytes: Callable[[bytes], None], received: bytearray
) -> None:
    """Entrega a quem chamou cada bloco do script e o guarda."""
    for line in lines:
        chunk = decode_line(line)
        if chunk:
            received += chunk
            on_bytes(chunk)


def read_console(
    link: JtagLink,
    on_bytes: Callable[[bytes], None],
    seconds: float = 0,
    send: bytes = b"",
    *,
    typed: TextIO | None = None,
) -> bytes:
    """Varre a UART, chamando on_bytes com cada bloco impresso.

    Parameters
    ----------
    link : JtagLink
        De qual cabo JTAG e chip ler.
    on_bytes : callable
        Chamada com cada bloco conforme chega.
    seconds : float, optional
        Por quanto tempo escutar; 0 (o padrão) escuta até ser
        interrompido.
    send : bytes, optional
        Bytes a entregar ao programa, um por varredura, no começo.
    typed : TextIO, optional
        Uma entrada cujas linhas são entregues ao programa conforme
        chegam (o teclado de um console interativo); o console termina
        com ela.

    Returns
    -------
    bytes
        Tudo o que foi lido.

    Raises
    ------
    RuntimeError
        O script saiu com erro.
    """
    cmd = [
        "quartus_stp",
        "-t",
        str(TCL_DIR / "uart_console.tcl"),
        link.hardware_name,
        link.device_name,
        str(seconds),
    ]
    if typed is not None:
        cmd.append("-")
    elif send:
        cmd.append(send.hex())
    received = bytearray()
    with start_tool(
        cmd,
        stdin=subprocess.PIPE if typed is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        if typed is not None:
            threading.Thread(
                target=_forward_typed,
                args=(typed, _pipe(process.stdin)),
                daemon=True,
            ).start()
        errors: list[str] = []
        reader = threading.Thread(
            target=_drain, args=(process.stderr, errors), daemon=True
        )
        reader.start()
        interrupted = False
        try:
            _deliver(_pipe(process.stdout), on_bytes, received)
        except KeyboardInterrupt:
            interrupted = True
            stop_process(process)
        except BaseException:
            stop_process(process)
            raise
        returncode = process.wait()
        reader.join(timeout=_STDERR_WAIT_S)
    if returncode not in (0, -15) and not interrupted:
        raise RuntimeError(
            f"uart_console.tcl failed ({returncode}): {''.join(errors)}"
        )
    return bytes(received)
