"""Constrói e roda a suíte de certificação ACT4 no cocotb/GHDL."""

from riscv_tools.certify.board import run_suite_on_board
from riscv_tools.certify.core import build_elfs, discover_elfs, run_suite

__all__ = ["build_elfs", "discover_elfs", "run_suite", "run_suite_on_board"]
