"""Detecção ao vivo do cabo JTAG e execução dos .tcl embutidos."""

from riscv_tools.jtag.hardware import (
    Cable,
    ChainDevice,
    detect_jtag_hardware,
    jtag_chain_healthy,
    parse_jtagconfig,
    read_cables,
    same_idcode,
)
from riscv_tools.jtag.link import JtagLink, run, run_tcl

__all__ = [
    "Cable",
    "ChainDevice",
    "JtagLink",
    "detect_jtag_hardware",
    "jtag_chain_healthy",
    "parse_jtagconfig",
    "read_cables",
    "run",
    "run_tcl",
    "same_idcode",
]
