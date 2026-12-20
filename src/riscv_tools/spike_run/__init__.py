"""Roda no Spike o ELF de um teste compilado e informa PASS/FAIL."""

from riscv_tools.spike_run.core import SpikeRunResult, run_elf

__all__ = ["SpikeRunResult", "run_elf"]
