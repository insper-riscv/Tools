"""Run a subprocess, streaming its output live and capturing it.

Shared by jtag.link.run and quartus_program.core._run_captured, so
that every Quartus call streams and captures its output the same way.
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

# Popen options that run_streaming sets itself; a caller cannot override
# them.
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
    """Terminate a process that still runs, and kill it if it stays.

    Parameters
    ----------
    process : subprocess.Popen
        The process; one that already ended is left alone.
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
    """Run cmd, echoing and capturing its output as it arrives.

    Each line is echoed as it arrives, so a long compile does not look
    like a hang. A CalledProcessError raised here carries the real
    .stdout and .stderr text, which a caller can classify. The program
    does not outlive the call: it is stopped on a timeout, on an error
    and on an interrupt.

    Parameters
    ----------
    cmd : list of str
        The command and its arguments.
    timeout : float or None, optional
        Seconds before the program is stopped; no limit by default.
    **kw : Any
        Extra Popen options (for example cwd). The pipes, the text mode
        and the buffering are always set by this function.

    Returns
    -------
    subprocess.CompletedProcess
        With text .stdout and .stderr.

    Raises
    ------
    subprocess.CalledProcessError
        cmd exited non-zero.
    ToolTimeoutError
        cmd ran past the timeout.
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
    """Give the seconds left before the deadline, if there is one."""
    return None if deadline is None else max(0.0, deadline - time.monotonic())


class _Stream:
    """One output of a program: decoded, echoed by line and kept."""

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
        """Take what arrived; empty data ends the output."""
        text = self._decoder.decode(data, final=not data)
        self._chunks.append(text)
        self._pending += text
        end = self._pending.rfind("\n") + 1 if data else len(self._pending)
        if end:
            self._echo.write(self._pending[:end])
            self._echo.flush()
            self._pending = self._pending[end:]

    def text(self) -> str:
        """Give everything that arrived."""
        return "".join(self._chunks)


def _pump(
    proc: subprocess.Popen[bytes], deadline: float | None
) -> tuple[str, str]:
    """Echo the output of proc as it arrives and return it.

    It reads what is there, never waiting for the end of a line, so one
    stream does not stall the other.

    Parameters
    ----------
    proc : subprocess.Popen
        A process started with stdout and stderr piped, unbuffered.
    deadline : float or None
        The `time.monotonic` instant to give up at.

    Returns
    -------
    tuple of str
        The stdout and the stderr text.

    Raises
    ------
    subprocess.TimeoutExpired
        The deadline passed with an output still open.
    """
    # Statically Popen.stdout/.stderr are `IO[bytes] | None`; both are
    # always real files here since the caller passed PIPE for each.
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
