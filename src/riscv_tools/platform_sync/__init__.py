"""Grava uma configuração de plataforma para o projeto que a consome."""

from riscv_tools.platform_sync.core import (
    PATH_KEYS,
    check_output,
    flatten,
    rebase,
    render,
    write_output,
)

__all__ = [
    "PATH_KEYS",
    "check_output",
    "flatten",
    "rebase",
    "render",
    "write_output",
]
