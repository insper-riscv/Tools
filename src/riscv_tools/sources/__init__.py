"""Emit the ordered list of source files of a target."""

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
