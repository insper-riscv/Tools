"""O leitor de argumentos e o ponto de entrada `main`."""

import argparse
import logging
import sys
from importlib.metadata import version

from riscv_tools import log_setup, run_overrides
from riscv_tools.cli.errors import EXPECTED
from riscv_tools.cli.parser_app import add_app_commands
from riscv_tools.cli.parser_asic import add_asic_commands
from riscv_tools.cli.parser_board import add_board_commands
from riscv_tools.cli.parser_board_group import add_board_group
from riscv_tools.cli.parser_board_id import add_board_id_commands
from riscv_tools.cli.parser_build import add_build_commands
from riscv_tools.cli.parser_build_libs import add_build_libs_command
from riscv_tools.cli.parser_catalog import add_catalog_commands
from riscv_tools.cli.parser_debug import add_debug_commands
from riscv_tools.cli.parser_extensions import add_extensions_command
from riscv_tools.cli.parser_fit import add_fit_commands
from riscv_tools.cli.parser_ipxact import add_ipxact_commands
from riscv_tools.cli.parser_multilib import add_multilib_commands
from riscv_tools.cli.parser_new_project import add_new_project_command
from riscv_tools.cli.parser_project import add_project_command
from riscv_tools.cli.parser_run import add_run_commands
from riscv_tools.cli.parser_tools import add_tool_commands
from riscv_tools.cli.parser_trace import add_trace_commands
from riscv_tools.memory_choice.memory import parse_override
from riscv_tools.quartus_root import prepend_to_path
from riscv_tools.run_overrides import RunOverrides

_COMMANDS_WITHOUT_CONFIG = frozenset(
    {
        "board",
        "vhdl-sort",
        "asic",
        "check-boards",
        "check-guides",
        "trace",
        "trace-compare",
        "check-memory-map",
        "check-names",
        "check-boot-size",
        "check-multilib",
        "build-libs",
        "calibrate",
        "debug",
        "debug-semihosting",
        "check-fit",
        "check-paths",
        "check-tree",
        "check-vhdl-style",
        "vsg-config",
        "vsg-rules",
        "vhdl-files",
        "extensions",
        "flash-image",
        "generate-config-pkg",
        "generate-memory-map",
        "ipxact",
        "new-project",
        "describe",
        "base",
        "platform",
        "profiles",
        "project",
        "sources",
    }
)
_WITHOUT_CONFIG_TEXT = ", ".join(sorted(_COMMANDS_WITHOUT_CONFIG))
LOG = logging.getLogger(__name__)

_DESCRIPTION = f"""Command-line entry point of ``riscv-tools``.

Usage: ``riscv-tools --config <config.yaml> <subcommand> ...``.

--config is the CONSUMING project's own config.yaml (memory map,
Quartus project paths, toolchain, etc.). These subcommands run without
it: {_WITHOUT_CONFIG_TEXT}.
Of those, `flash-image send` still needs it.
"""


def build_parser() -> argparse.ArgumentParser:
    """Monta o leitor de argumentos com os subcomandos.

    Returns
    -------
    argparse.ArgumentParser
        O leitor da raiz, sem ter lido nenhum argumento.
    """
    parser = argparse.ArgumentParser(
        prog="riscv-tools",
        allow_abbrev=False,
        description=_DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=version("riscv-tools"),
        help="Print the installed version of riscv-tools and exit",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to the consuming project's config.yaml (not needed by: "
        f"{_WITHOUT_CONFIG_TEXT}; `flash-image send` needs it)",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Consuming project's root dir (default: cwd)",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="Profile (rv32im, rv32em_zicsr, ...) in place of the one the "
        "`core` block of the platform.yaml stands for, whose extensions "
        "outside the specification stay; it sets the base ISA, the "
        "generics of the simulation and the generated VHDL package",
    )
    parser.add_argument(
        "--memory",
        default=None,
        help="Memories and caches in place of the ones of the platform: a "
        "comma list such as instr=ext,data=int,icache=on,dcache=4096 "
        "(instr, the instructions, and data take int or ext; icache and "
        "dcache take on, off or a size in bits)",
    )
    parser.add_argument(
        "--board",
        dest="select_board",
        default=None,
        help="Board to use, in place of the `board:` of the platform "
        "(RISCV_TOOLS_BOARD)",
    )
    parser.add_argument(
        "--board-id",
        dest="select_board_id",
        default=None,
        help="Entry of the host inventory to use (RISCV_TOOLS_BOARD_ID)",
    )
    parser.add_argument(
        "--cable",
        dest="select_cable",
        default=None,
        help="Force the JTAG cable name; the IDCODE is still checked "
        "(RISCV_TOOLS_CABLE)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Show diagnostics on stderr (twice for debug), such as the "
        "external programs that run",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="count",
        default=0,
        help="Show only errors on stderr",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    add_build_commands(sub)
    add_board_commands(sub)
    add_board_group(sub)
    add_board_id_commands(sub)
    add_run_commands(sub)
    add_debug_commands(sub)
    add_tool_commands(sub)
    add_trace_commands(sub)
    add_extensions_command(sub)
    add_multilib_commands(sub)
    add_build_libs_command(sub)
    add_catalog_commands(sub)
    add_fit_commands(sub)
    add_ipxact_commands(sub)
    add_new_project_command(sub)
    add_app_commands(sub)
    add_asic_commands(sub)
    add_project_command(sub)
    return parser


def main() -> None:
    """Ponto de entrada da linha de comando (script `riscv-tools`).

    Monta o leitor de argumentos, registra cada subcomando e despacha
    para o cmd_* dele. Lê sys.argv pelo argparse, sem parâmetros.

    Returns
    -------
    None
        Sai com status diferente de zero em erro de argumento, ou com o
        que a função cmd_* despachada causar (veja Returns/Raises de
        cada uma).
    """
    # Quartus de QUARTUS_ROOT e QUARTUS_VERSION (ou de /opt/altera_lite)
    # alcançável pelos subprocessos sem exigir o PATH do usuário.
    prepend_to_path()
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:])
    log_setup.configure(args.verbose, args.quiet)
    LOG.debug("command %s", args.command)
    try:
        memory = None if args.memory is None else parse_override(args.memory)
    except ValueError as error:
        parser.error(str(error))
    run_overrides.activate(
        RunOverrides(
            profile=args.profile,
            memory=memory,
            board=args.select_board,
            board_id=args.select_board_id,
            cable=args.select_cable,
        )
    )
    if args.command not in _COMMANDS_WITHOUT_CONFIG and args.config is None:
        parser.error("--config is required for this subcommand")
    try:
        args.func(args)
    except EXPECTED as error:
        LOG.debug("command failed", exc_info=True)
        sys.exit(f"riscv-tools {args.command}: {error}")
