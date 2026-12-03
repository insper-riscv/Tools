"""A leitura de várias palavras do editor de memória."""

import subprocess
from collections.abc import Callable

import pytest
from support import check_equal

from riscv_tools.jtag import JtagLink
from riscv_tools.mem_edit import core

LINK = JtagLink("cable", "chip")


def reply(text: str) -> Callable[..., subprocess.CompletedProcess[str]]:
    """Stand for run_tcl: answer with the given `WORDS=` values."""

    def run(*_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 0, f"WORDS={text}\n", "")

    return run


@pytest.mark.parametrize(
    ("text", "count", "words"),
    [
        (f"{3:032b}", 1, [3]),
        (f"{0x80000000:032b}{7:032b}", 2, [7, 0x80000000]),
        (f"{9:032b} {5:032b}", 2, [5, 9]),
        ("12 34", 2, [12, 34]),
    ],
)
def test_words_come_in_address_order(
    monkeypatch: pytest.MonkeyPatch, text: str, count: int, words: list[int]
) -> None:
    """Palavras coladas em bits vêm da maior para a menor posição."""
    monkeypatch.setattr(core, "run_tcl", reply(text))
    check_equal(core.read_words(LINK, 0, 0, count), words)


def test_a_reply_with_the_wrong_number_of_words_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Uma resposta curta não passa como leitura."""
    monkeypatch.setattr(core, "run_tcl", reply(f"{1:032b}"))
    with pytest.raises(RuntimeError, match="1 words, not 2"):
        core.read_words(LINK, 0, 0, 2)
