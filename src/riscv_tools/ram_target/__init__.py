"""Onde a memória de dados fica e como o host a alcança."""

from riscv_tools.ram_target.core import (
    RamPart,
    RamTarget,
    SdramDebugRam,
    SegmentedRam,
    debug_link,
    read_words,
    spans,
    sparse_mif_words,
    target_from_config,
    write_word,
    write_words,
)

__all__ = [
    "RamPart",
    "RamTarget",
    "SdramDebugRam",
    "SegmentedRam",
    "debug_link",
    "read_words",
    "spans",
    "sparse_mif_words",
    "target_from_config",
    "write_word",
    "write_words",
]
