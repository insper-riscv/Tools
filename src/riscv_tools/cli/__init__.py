"""Ponto de entrada da linha de comando do ``riscv-tools``.

Uso: ``riscv-tools --config <config.yaml> <subcomando> ...``. Um
subcomando exige o config.yaml do projeto, a não ser que esteja em
`parser._COMMANDS_WITHOUT_CONFIG`, cujos nomes o `riscv-tools --help`
imprime.
"""

from riscv_tools.cli.board_cmd import (
    cmd_console,
    cmd_display,
    cmd_dump_ram,
    cmd_htif,
    cmd_program,
    cmd_write_rom,
    cmd_zero_ram,
)
from riscv_tools.cli.certify_cmd import cmd_certify, cmd_certify_board
from riscv_tools.cli.compile_cmd import cmd_compile
from riscv_tools.cli.config_pkg_cmd import cmd_generate_config_pkg
from riscv_tools.cli.discovery import discover_tests
from riscv_tools.cli.golden_cmd import cmd_generate_golden, cmd_generate_header
from riscv_tools.cli.parser import main
from riscv_tools.cli.spike_cmd import cmd_spike_run
from riscv_tools.cli.suite_cmd import cmd_run, cmd_sim, filter_manifest
from riscv_tools.cli.tools_cmd import (
    cmd_check_memory_map,
    cmd_check_paths,
    cmd_generate_memory_map,
    cmd_profiles,
    cmd_timing_paths,
    cmd_vhdl_sort,
)

__all__ = [
    "cmd_certify",
    "cmd_certify_board",
    "cmd_check_memory_map",
    "cmd_check_paths",
    "cmd_compile",
    "cmd_console",
    "cmd_display",
    "cmd_dump_ram",
    "cmd_generate_config_pkg",
    "cmd_generate_golden",
    "cmd_generate_header",
    "cmd_generate_memory_map",
    "cmd_htif",
    "cmd_profiles",
    "cmd_program",
    "cmd_run",
    "cmd_sim",
    "cmd_spike_run",
    "cmd_timing_paths",
    "cmd_vhdl_sort",
    "cmd_write_rom",
    "cmd_zero_ram",
    "discover_tests",
    "filter_manifest",
    "main",
]
