"""Ordena fontes VHDL numa ordem de dependência que o GHDL analisa."""

from riscv_tools.vhdl_sort.core import strip_comments, topo_sort

__all__ = ["strip_comments", "topo_sort"]
