"""Testes do golden agrupado em palavras, sem Spike nem GCC."""

import sys
from pathlib import Path

import pytest
from support import check_equal

from riscv_tools import golden_generator
from riscv_tools.cli.parser import main
from riscv_tools.golden_generator import group_words, word_range
from riscv_tools.spike_exec import SpikeTarget

BYTES = {0x10 + i: 0x11 * (i + 1) for i in range(8)}


def test_group_words_joins_32_bits_little_endian() -> None:
    """O agrupamento une 4 bytes numa palavra little-endian."""
    check_equal(group_words(BYTES, 4), {0x10: 0x44332211, 0x14: 0x88776655})


def test_group_words_joins_64_bits_little_endian() -> None:
    """O agrupamento une 8 bytes numa palavra little-endian."""
    check_equal(group_words(BYTES, 8), {0x10: 0x8877665544332211})


def test_group_words_rejects_an_incomplete_word() -> None:
    """O agrupamento rejeita uma palavra com bytes faltando."""
    with pytest.raises(ValueError, match="all of its 8 bytes"):
        group_words({0x10 + i: 1 for i in range(4)}, 8)


def test_word_range_rounds_the_end_up() -> None:
    """A faixa arredonda o fim para cima em palavras inteiras."""
    check_equal(word_range((0x10, 0x15), 4), (0x10, 0x18))
    check_equal(word_range((0x10, 0x15), 8), (0x10, 0x18))
    check_equal(word_range((0x10, 0x20), 8), (0x10, 0x20))


def test_word_range_rejects_an_unaligned_start() -> None:
    """A faixa rejeita início que não é múltiplo do tamanho."""
    with pytest.raises(ValueError, match="not aligned"):
        word_range((0x14, 0x20), 8)


def test_generate_golden_starts_at_the_configured_entry_symbol(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """O subcomando parte do `emulator.entry_symbol` do projeto."""
    config = tmp_path / "config.yaml"
    config.write_text(
        "emulator:\n"
        "  entry_symbol: reset_vector\n"
        "memory:\n"
        "  instr_words: 16\n"
        "  data_base: 0x8000\n"
        "  data_words: 16\n",
        encoding="utf-8",
    )
    seen: list[str] = []

    def fake(
        target: SpikeTarget, *_args: object, **_kwargs: object
    ) -> dict[int, int]:
        seen.append(target.entry_symbol)
        return {}

    monkeypatch.setattr(golden_generator, "generate_golden", fake)
    argv = ["riscv-tools", "--config", str(config), "generate-golden"]
    argv += ["t.elf", "--march", "rv32i", "--start", "0x8000"]
    argv += ["--end", "0x8004", "--out", str(tmp_path / "g.json")]
    monkeypatch.setattr(sys, "argv", argv)
    main()
    check_equal(seen, ["reset_vector"])
