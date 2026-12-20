"""Testes do golden agrupado em palavras, sem Spike nem GCC."""

import pytest
from support import check_equal

from riscv_tools.golden_generator import group_words, word_range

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
