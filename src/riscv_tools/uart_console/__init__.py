"""Lê a saída do programa pela JTAG UART enquanto ele roda."""

from riscv_tools.uart_console.core import decode_line, read_console

__all__ = ["decode_line", "read_console"]
