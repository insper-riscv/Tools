"""Uma placa falsa para os testes de `certify.board`."""

from collections.abc import Callable

import pytest

from riscv_tools.certify import board


def _nothing() -> None:
    """Não faz nada."""


def fake_sdram(
    monkeypatch: pytest.MonkeyPatch,
    on_fill: Callable[[], None] = _nothing,
    on_load: Callable[[], None] = _nothing,
) -> None:
    """Troca a porta de depuração da SDRAM; todo `tohost` lê PASS."""

    def fill(*_a: object) -> None:
        on_fill()

    def load_words(*_a: object) -> None:
        on_load()

    def read_words(*_a: object) -> list[int]:
        return [1]

    monkeypatch.setattr(board.sdram_debug, "fill", fill)
    monkeypatch.setattr(board.sdram_debug, "load_words", load_words)
    monkeypatch.setattr(board.sdram_debug, "read_words", read_words)
