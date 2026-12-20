"""Roda um subprocesso, repassando a saída ao vivo e capturando-a.

Compartilhado por jtag.link.run e quartus_program.core._run_captured,
para que toda chamada ao Quartus repasse e capture a saída do mesmo
jeito.
"""

import codecs
import io
import locale
import os
import selectors
import subprocess
import sys
import time
from typing import IO, Any, TextIO, cast

from riscv_tools.process import NO_LIMIT, ToolTimeoutError, start_tool

# Opções do Popen que o próprio run_streaming define; o chamador não
# pode sobrescrevê-las.
_FORCED_KWARGS = (
    "stdout",
    "stderr",
    "text",
    "universal_newlines",
    "encoding",
    "errors",
    "bufsize",
    "capture_output",
)
_CHUNK_BYTES = 65536
_TERMINATE_WAIT_S = 5.0


def stop_process(process: subprocess.Popen[Any]) -> None:
    """Termina um processo que ainda roda e o mata se ele continuar.

    Parameters
    ----------
    process : subprocess.Popen
        O processo; um que já terminou fica como está.
    """
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=_TERMINATE_WAIT_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run_streaming(
    cmd: list[str], *, timeout: float | None = NO_LIMIT, **kw: Any
) -> subprocess.CompletedProcess[str]:
    """Roda cmd, mostrando e capturando a saída à medida que chega.

    Cada linha é mostrada assim que chega, para uma compilação longa
    não parecer travada. Um CalledProcessError levantado aqui leva o
    texto real de .stdout e .stderr, que o chamador pode classificar. O
    programa não sobrevive à chamada: é parado no timeout, em um erro e
    em uma interrupção.

    Parameters
    ----------
    cmd : list of str
        O comando e seus argumentos.
    timeout : float or None, optional
        Segundos antes de o programa ser parado; por padrão, sem limite.
    **kw : Any
        Opções extras do Popen (por exemplo, cwd). Os pipes, o modo
        texto e o buffering são sempre definidos por esta função.

    Returns
    -------
    subprocess.CompletedProcess
        Com .stdout e .stderr em texto.

    Raises
    ------
    subprocess.CalledProcessError
        cmd terminou com status diferente de zero.
    ToolTimeoutError
        cmd passou do timeout.
    """
    print("+", " ".join(str(c) for c in cmd))
    for forced in _FORCED_KWARGS:
        kw.pop(forced, None)
    deadline = None if timeout is None else time.monotonic() + timeout
    with start_tool(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        **kw,
    ) as proc:
        try:
            stdout_text, stderr_text = _pump(proc, deadline)
            returncode = proc.wait(timeout=_remaining(deadline))
        except subprocess.TimeoutExpired as error:
            raise ToolTimeoutError(f"{cmd[0]} ran past {timeout} s") from error
        finally:
            stop_process(proc)
    if returncode != 0:
        raise subprocess.CalledProcessError(
            returncode, cmd, output=stdout_text, stderr=stderr_text
        )
    return subprocess.CompletedProcess(
        cmd, returncode, stdout_text, stderr_text
    )


def _remaining(deadline: float | None) -> float | None:
    """Devolve os segundos que faltam para o prazo, se houver um."""
    return None if deadline is None else max(0.0, deadline - time.monotonic())


class _Stream:
    """Uma saída do programa: decodificada, mostrada e guardada."""

    def __init__(self, echo: TextIO) -> None:
        encoding = locale.getpreferredencoding(False)
        self._decoder = io.IncrementalNewlineDecoder(
            codecs.getincrementaldecoder(encoding)(errors="replace"),
            translate=True,
        )
        self._echo = echo
        self._pending = ""
        self._chunks: list[str] = []

    def feed(self, data: bytes) -> None:
        """Recebe o que chegou; dados vazios encerram a saída."""
        text = self._decoder.decode(data, final=not data)
        self._chunks.append(text)
        self._pending += text
        end = self._pending.rfind("\n") + 1 if data else len(self._pending)
        if end:
            self._echo.write(self._pending[:end])
            self._echo.flush()
            self._pending = self._pending[end:]

    def text(self) -> str:
        """Devolve tudo o que chegou."""
        return "".join(self._chunks)


def _pump(
    proc: subprocess.Popen[bytes], deadline: float | None
) -> tuple[str, str]:
    """Mostra a saída de proc à medida que chega e a devolve.

    Lê o que houver, sem nunca esperar o fim de uma linha, de modo que
    um fluxo não trava o outro.

    Parameters
    ----------
    proc : subprocess.Popen
        Um processo iniciado com stdout e stderr em pipe, sem buffer.
    deadline : float or None
        O instante de `time.monotonic` em que desistir.

    Returns
    -------
    tuple of str
        O texto do stdout e o do stderr.

    Raises
    ------
    subprocess.TimeoutExpired
        O prazo passou com uma saída ainda aberta.
    """
    # Para a análise estática, Popen.stdout/.stderr são
    # `IO[bytes] | None`; aqui os dois são sempre arquivos reais, pois o
    # chamador passou PIPE para cada um.
    stdout, stderr = _Stream(sys.stdout), _Stream(sys.stderr)
    with selectors.DefaultSelector() as sel:
        sel.register(
            cast(IO[bytes], proc.stdout), selectors.EVENT_READ, stdout
        )
        sel.register(
            cast(IO[bytes], proc.stderr), selectors.EVENT_READ, stderr
        )
        while sel.get_map():
            left = _remaining(deadline)
            if left == 0:
                raise subprocess.TimeoutExpired(proc.args, 0)
            for key, _ in sel.select(left):
                data = os.read(key.fd, _CHUNK_BYTES)
                key.data.feed(data)
                if not data:
                    sel.unregister(key.fileobj)
    return stdout.text(), stderr.text()
