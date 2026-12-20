"""Compara um dump de RAM com um JSON golden de valores de byte."""

from riscv_tools.mem_validator.core import (
    compare,
    compare_bytes,
    golden_word_offsets,
    load_golden,
    parse_mif_words,
    words_to_bytes,
)

__all__ = [
    "compare",
    "compare_bytes",
    "golden_word_offsets",
    "load_golden",
    "parse_mif_words",
    "words_to_bytes",
]
