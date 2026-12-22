"""Confere se todas as cópias do mapa de uma plataforma concordam."""

from riscv_tools.core_map.profile import resolve, set_override
from riscv_tools.memory_choice.memory import (
    set_override as set_memory_override,
)
from riscv_tools.memory_choice.memory_problems import notes as memory_notes
from riscv_tools.memory_map.checks import (
    check_memory_map,
    skipped_checks,
)
from riscv_tools.memory_map.config_view import config_from_platform
from riscv_tools.memory_map.core import Mismatch, load_platform, symbols
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.generate import check_all, render_all, write_all
from riscv_tools.memory_map.validation import validate_platform

__all__ = [
    "Mismatch",
    "check_all",
    "check_memory_map",
    "config_from_platform",
    "evaluate",
    "load_platform",
    "memory_notes",
    "render_all",
    "resolve",
    "set_memory_override",
    "set_override",
    "skipped_checks",
    "symbols",
    "validate_platform",
    "write_all",
]
