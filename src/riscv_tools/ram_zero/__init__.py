"""Zera por JTAG a memória de dados, sem reprogramar.

As partes guardadas em lógica (storage: lut) só zeram ao programar a
FPGA.
"""

from riscv_tools.ram_zero.core import zero_ram

__all__ = ["zero_ram"]
