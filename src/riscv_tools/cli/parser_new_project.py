"""Register the subcommand that creates a project."""

import argparse
from typing import Any

from riscv_tools.cli.new_project_cmd import cmd_new_project
from riscv_tools.cli.parser_util import add_command
from riscv_tools.new_project import (
    CONSOLES,
    DEFAULT_SOURCE,
    LANGUAGES,
    TARGETS,
)


def add_new_project_command(sub: Any) -> None:
    """Register `new-project` and its options.

    Parameters
    ----------
    sub : Any
        The subparsers of the main parser.
    """
    p = add_command(
        sub,
        cmd_new_project,
        "new-project",
        description="Create a project: download the Platform and the "
        "modules, build the platform of a known board from the choices and "
        "print a short help",
    )
    p.add_argument(
        "--new",
        dest="project_title",
        metavar="NAME",
        help="Name of the new project: letters, digits, spaces, hyphens "
        "and underscores; the identifier for the folder and the platform "
        "is derived from it",
    )
    p.add_argument(
        "--board",
        dest="project_board",
        help="Board of the catalog the platform is built on",
    )
    p.add_argument(
        "--profile",
        dest="project_profile",
        help="Profile of the core, such as rv32im_zicclsm_zicntr_zihpm "
        "(default: every extension of the core)",
    )
    p.add_argument(
        "--peripherals",
        dest="project_peripherals",
        metavar="LIST",
        help="Peripherals to write, separated by commas, among the ones "
        "the board offers (uart, clint, plic, ledr, sw, key, hex, gpio and "
        "the ones of its buses); the uart of the console is always "
        "listed",
    )
    p.add_argument(
        "--instr",
        dest="rom",
        metavar="SIZE",
        help="Instruction memory size, such as 64K",
    )
    p.add_argument(
        "--data",
        dest="ram",
        metavar="SIZE",
        help="Data memory size, such as 64K",
    )
    # Grafias anteriores, fora da ajuda (`riscv_tools.memory_names`).
    p.add_argument("--rom", dest="rom", help=argparse.SUPPRESS)
    p.add_argument("--ram", dest="ram", help=argparse.SUPPRESS)
    p.add_argument("--icache", help="Instruction cache size in bits, or off")
    p.add_argument("--dcache", help="Data cache size in bits, or off")
    p.add_argument(
        "--dir",
        default=".",
        help="Folder the project folder is created in (default: .)",
    )
    p.add_argument(
        "--source",
        default=DEFAULT_SOURCE,
        help="Address of the Platform repository to download",
    )
    p.add_argument(
        "--repo",
        help="Use this workspace (the folder that mounts the Platform and "
        "the modules) instead of downloading one",
    )
    p.add_argument(
        "--target",
        choices=TARGETS,
        default="fpga",
        help="What the project is for (default: fpga; simulation and asic "
        "have no board)",
    )
    p.add_argument(
        "--console",
        choices=CONSOLES,
        help="Console of the programs: jtag or pinos (the UART on two pins "
        "of the board); default: the one of the target",
    )
    p.add_argument(
        "--software",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Write what compiles C programs (default: --software)",
    )
    p.add_argument(
        "--spec",
        metavar="FILE",
        help="JSON document with the choices (- reads stdin); the answer "
        "is a JSON document and the other choices are not read",
    )
    p.add_argument(
        "--base",
        help="Copy this local base (`base fetch`) instead of downloading",
    )
    p.add_argument(
        "--no-generate",
        action="store_true",
        help="Write the platform but do not generate the files from it",
    )
    p.add_argument(
        "--lang",
        choices=LANGUAGES,
        default="pt",
        help="Language of the printed help (default: pt)",
    )
