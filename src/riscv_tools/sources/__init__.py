"""Emite a lista ordenada dos arquivos fonte de um alvo."""

from riscv_tools.sources.core import (
    VARIANTS,
    SourcesError,
    closure_needs,
    ordered_sources,
    workspace,
)

__all__ = [
    "VARIANTS",
    "SourcesError",
    "closure_needs",
    "ordered_sources",
    "workspace",
]
