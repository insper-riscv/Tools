"""Confere se a árvore de um repositório tem o layout comum a todos."""

from riscv_tools.tree_check.core import (
    FORMAL_FILES,
    KINDS,
    STANDARD_FILES,
    VHDL_FILES,
    check_tree,
    opt_in_rules,
    rule_names,
)

__all__ = [
    "FORMAL_FILES",
    "KINDS",
    "STANDARD_FILES",
    "VHDL_FILES",
    "check_tree",
    "opt_in_rules",
    "rule_names",
]
