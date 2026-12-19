"""run_streaming: it echoes, captures and never leaves the child."""

import selectors
import sys
import time

import pytest
from support import check, check_equal

from riscv_tools.proc import run_streaming
from riscv_tools.process import ToolTimeoutError, run_tool

PYTHON = sys.executable
# Bem menos que os 30 s que o filho dormiria se não fosse encerrado.
PROMPT_S = 10

# Linha sem fim no stderr e depois mais stdout do que cabe no pipe.
UNFINISHED = (
    "import sys;sys.stderr.write('partial');sys.stderr.flush();"
    "sys.stdout.write('line\\n' * 100000)"
)
CALLER = (
    "import sys\n"
    "from riscv_tools.proc import run_streaming\n"
    "done = run_streaming([sys.executable, '-c', sys.argv[1]])\n"
    "sys.stderr.write(f'\\n{len(done.stdout)} {done.stderr}')\n"
)


def test_both_streams_are_captured_and_echoed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The text comes back and is also printed, newlines translated."""
    code = "import sys;print('a', end='\\r\\n');sys.stderr.write('b')"
    done = run_streaming([PYTHON, "-c", code])
    check_equal((done.stdout, done.stderr), ("a\n", "b"), "captured")
    printed = capsys.readouterr()
    check(printed.out.endswith("a\n"))
    check_equal(printed.err, "b", "stderr echo")


def test_a_line_without_end_does_not_stall_the_other_stream() -> None:
    """Reading one stream never blocks the other."""
    done = run_tool(
        [PYTHON, "-c", CALLER, UNFINISHED],
        timeout=30,
        capture_output=True,
        text=True,
    )
    check(done.stderr.endswith("\n500000 partial"))


def test_the_timeout_kills_the_program() -> None:
    """A program past its time is stopped."""
    start = time.monotonic()
    with pytest.raises(ToolTimeoutError, match="ran past"):
        run_streaming(
            [PYTHON, "-c", "import time; time.sleep(30)"], timeout=0.5
        )
    check(time.monotonic() - start < PROMPT_S)


class _BrokenOutput:
    """A terminal that fails on the output of the program."""

    def write(self, text: str) -> None:
        """Fail on what the program printed, not on the command."""
        if text == "x\n":
            raise OSError("broken terminal")

    def flush(self) -> None:
        """Do nothing."""


def test_an_error_while_echoing_stops_the_program(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The caller does not wait for a program it gave up on."""
    code = "import time; print('x', flush=True); time.sleep(30)"
    monkeypatch.setattr(sys, "stdout", _BrokenOutput())
    start = time.monotonic()
    with pytest.raises(OSError, match="broken terminal"):
        run_streaming([PYTHON, "-c", code])
    check(time.monotonic() - start < PROMPT_S)


def test_the_selector_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """No file descriptor is left to the garbage collector."""
    made: list[selectors.BaseSelector] = []
    real = selectors.DefaultSelector

    def build() -> selectors.BaseSelector:
        made.append(real())
        return made[-1]

    monkeypatch.setattr(selectors, "DefaultSelector", build)
    run_streaming([PYTHON, "-c", "pass"])
    # um seletor fechado não tem mais o mapa de registros
    check_equal([sel.get_map() for sel in made], [None], "closed")
