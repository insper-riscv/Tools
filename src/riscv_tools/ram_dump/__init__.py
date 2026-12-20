"""Faz por JTAG o dump da memória de dados inteira em um .mif."""

from riscv_tools.ram_dump.core import dump_ram, dump_region, save_region

__all__ = ["dump_ram", "dump_region", "save_region"]
