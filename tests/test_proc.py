"""run_streaming: ecoa, captura e nunca abandona o filho."""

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
    """O texto volta e também é impresso, com quebras traduzidas."""
    code = "import sys;print('a', end='\\r\\n');sys.stderr.write('b')"
    done = run_streaming([PYTHON, "-c", code])
    check_equal((done.stdout, done.stderr), ("a\n", "b"), "captured")
    printed = capsys.readouterr()
    check(printed.out.endswith("a\n"))
    check_equal(printed.err, "b", "stderr echo")


def test_a_line_without_end_does_not_stall_the_other_stream() -> None:
    """Ler um fluxo nunca bloqueia o outro."""
    done = run_tool(
        [PYTHON, "-c", CALLER, UNFINISHED],
        timeout=30,
        capture_output=True,
        text=True,
    )
    check(done.stderr.endswith("\n500000 partial"))


def test_the_timeout_kills_the_program() -> None:
    """Um programa que passa do tempo é parado."""
    start = time.monotonic()
    with pytest.raises(ToolTimeoutError, match="ran past"):
        run_streaming(
            [PYTHON, "-c", "import time; time.sleep(30)"], timeout=0.5
        )
    check(time.monotonic() - start < PROMPT_S)


class _BrokenOutput:
    """Um terminal que falha na saída do programa."""

    def write(self, text: str) -> None:
        """Falha no que o programa imprimiu, não no comando."""
        if text == "x\n":
            raise OSError("broken terminal")

    def flush(self) -> None:
        """Não faz nada."""


def test_an_error_while_echoing_stops_the_program(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O chamador não espera um programa de que desistiu."""
    code = "import time; print('x', flush=True); time.sleep(30)"
    monkeypatch.setattr(sys, "stdout", _BrokenOutput())
    start = time.monotonic()
    with pytest.raises(OSError, match="broken terminal"):
        run_streaming([PYTHON, "-c", code])
    check(time.monotonic() - start < PROMPT_S)


def test_the_selector_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nenhum descritor de arquivo fica para o coletor de lixo."""
    made: list[selectors.BaseSelector] = []
    real = selectors.DefaultSelector

    def build() -> selectors.BaseSelector:
        made.append(real())
        return made[-1]

    monkeypatch.setattr(selectors, "DefaultSelector", build)
    run_streaming([PYTHON, "-c", "pass"])
    # um seletor fechado não tem mais o mapa de registros
    check_equal([sel.get_map() for sel in made], [None], "closed")
