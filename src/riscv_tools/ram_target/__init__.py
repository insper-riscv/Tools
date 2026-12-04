"""Where a project's RAM lives and how the host reaches it over JTAG."""

from riscv_tools.ram_target.core import (
    RamTarget,
    SdramDebugRam,
    check_one_memory,
    read_words,
    sparse_mif_words,
    target_from_config,
    write_word,
)

__all__ = [
    "RamTarget",
    "SdramDebugRam",
    "check_one_memory",
    "read_words",
    "sparse_mif_words",
    "target_from_config",
    "write_word",
]
