"""Registra os subcomandos da depuração em nível de fonte."""

import argparse
from typing import Any

from riscv_tools import debug_session
from riscv_tools.cli.debug_cmd import cmd_debug, cmd_debug_semihosting
from riscv_tools.cli.parser_util import add_command


def _add_target_options(p: argparse.ArgumentParser) -> None:
    """Acrescenta o que escolhe e alcança o alvo.

    Parameters
    ----------
    p : argparse.ArgumentParser
        O analisador de `debug`.
    """
    p.add_argument("elf", help="The program, built with -g")
    p.add_argument(
        "--platform",
        required=True,
        help="Platform YAML: gives the -march and the memory map",
    )
    p.add_argument(
        "--target",
        choices=debug_session.TARGETS,
        default=debug_session.SPIKE,
        help="spike starts the reference simulator; remote-bitbang attaches "
        "to a JTAG server that already listens, such as the cocotb one",
    )
    p.add_argument("--march", help="-march in place of the platform's")
    p.add_argument(
        "--spike",
        help="Spike with the debug module at address 0 (default: spike-debug "
        "when installed, else spike)",
    )
    p.add_argument(
        "--adapter",
        metavar="FILE",
        help="OpenOCD script of a board adapter, in place of remote_bitbang",
    )
    p.add_argument("--jtag-port", type=int, default=debug_session.Ports.jtag)
    p.add_argument("--gdb-port", type=int, default=debug_session.Ports.gdb)
    p.add_argument(
        "--irlen",
        type=int,
        default=debug_session.DEFAULT_IRLEN,
        help="Bits of the JTAG instruction register",
    )


def _add_gdb_options(p: argparse.ArgumentParser) -> None:
    """Acrescenta o que diz respeito ao GDB e ao semihosting.

    Parameters
    ----------
    p : argparse.ArgumentParser
        O analisador de `debug`.
    """
    p.add_argument("--rust", action="store_true", help="Use rust-gdb")
    p.add_argument("--gdb", help="GDB to run, in place of the default")
    p.add_argument(
        "-ex",
        "--ex",
        action="append",
        default=[],
        metavar="COMMAND",
        help="GDB command to run after attaching, repeatable; GDB then runs "
        "in batch",
    )
    p.add_argument(
        "--gdb-script",
        action="append",
        default=[],
        metavar="FILE",
        help="More GDB script to source, such as the gdbinit of build-libs",
    )
    p.add_argument(
        "--no-load",
        action="store_true",
        help="Do not write the program into the target",
    )
    p.add_argument(
        "--semihosting-dir",
        metavar="DIR",
        help="Folder of the host files of semihosting (default: the project "
        "root)",
    )
    p.add_argument("--no-semihosting", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--serve",
        action="store_true",
        help="Start the servers and wait, for the GDB of an editor",
    )
    mode.add_argument(
        "--files-only",
        action="store_true",
        help="Write openocd.cfg and gdbinit and stop",
    )
    p.add_argument(
        "--out",
        metavar="DIR",
        help="Keep the scripts and the logs here (default: a temporary "
        "folder, or build/debug with --files-only)",
    )


def add_debug_commands(sub: Any) -> None:
    """Registra `debug` e `debug-semihosting`.

    Parameters
    ----------
    sub : Any
        Os subanalisadores do analisador principal.
    """
    p = add_command(
        sub,
        cmd_debug,
        "debug",
        description=(
            "Debug a program with OpenOCD and GDB on Spike or on a JTAG "
            "server, with semihosting. Only debug programs you trust: "
            "semihosting reads and writes files of this computer"
        ),
    )
    _add_target_options(p)
    _add_gdb_options(p)

    p = add_command(
        sub,
        cmd_debug_semihosting,
        "debug-semihosting",
        description="Write the semihosting module of a Rust program",
    )
    p.add_argument(
        "--out", required=True, help="Source folder of the crate, e.g. src"
    )
