"""Salva por JTAG a memória de dados em um .mif e regiões da SDRAM.

Uma memória de dados dentro da FPGA é salva inteira; na SDRAM ou numa
memória segmentada, só as palavras pedidas.
"""

from riscv_tools.ram_dump.core import dump_ram, dump_region, save_region

__all__ = ["dump_ram", "dump_region", "save_region"]
