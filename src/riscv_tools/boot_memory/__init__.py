"""Gera o bootloader fixo e comum (boot_memory.S) uma vez por execução."""

from riscv_tools.boot_memory.core import (
    BootMemoryOptions,
    boot_gcc_args,
    build_boot_memory,
)

__all__ = ["BootMemoryOptions", "boot_gcc_args", "build_boot_memory"]
