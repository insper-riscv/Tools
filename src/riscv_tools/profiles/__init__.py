"""Expande uma especificação de perfis em perfis válidos de núcleo."""

from riscv_tools.profiles.core import (
    Base,
    Extension,
    Profile,
    Spec,
    expand,
    load_spec,
    profile_of,
)
from riscv_tools.profiles.lookup import combinations, find, sample

__all__ = [
    "Base",
    "Extension",
    "Profile",
    "Spec",
    "combinations",
    "expand",
    "find",
    "load_spec",
    "profile_of",
    "sample",
]
