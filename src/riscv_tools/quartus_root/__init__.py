"""Acha o Quartus da máquina e o coloca no PATH."""

from riscv_tools.quartus_root.core import (
    DEFAULT_ROOT,
    DEFAULT_VERSION,
    ROOT_VAR,
    VERSION_VAR,
    bin_dir,
    prepend_to_path,
)

__all__ = [
    "DEFAULT_ROOT",
    "DEFAULT_VERSION",
    "ROOT_VAR",
    "VERSION_VAR",
    "bin_dir",
    "prepend_to_path",
]
