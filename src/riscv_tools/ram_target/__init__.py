"""Where the data memory lives and how the host reaches it."""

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
