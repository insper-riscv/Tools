"""Confere um repositório contra os guias da organização."""

from riscv_tools.guides.core import Report, check_guides
from riscv_tools.guides.model import (
    EXIT_MISSING_TOOL,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATIONS,
    LANGUAGES,
    Violation,
)

__all__ = [
    "EXIT_MISSING_TOOL",
    "EXIT_OK",
    "EXIT_USAGE",
    "EXIT_VIOLATIONS",
    "LANGUAGES",
    "Report",
    "Violation",
    "check_guides",
]
