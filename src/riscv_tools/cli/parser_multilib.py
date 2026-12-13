"""Register the subcommand that checks the library of a request."""

from typing import Any

from riscv_tools.cli.multilib_cmd import cmd_check_multilib
from riscv_tools.cli.parser_util import add_command
from riscv_tools.multilib import GCC


def add_multilib_commands(sub: Any) -> None:
    """Register `check-multilib`.

    Parameters
    ----------
    sub : Any
        The subparsers of the main parser.
    """
    p = add_command(
        sub,
        cmd_check_multilib,
        "check-multilib",
        description=(
            "Check that the libraries the GCC picks for a -march and -mabi "
            "serve them, reading the architecture their objects record"
        ),
    )
    p.add_argument("--march", help="-march to check, with --mabi")
    p.add_argument("--mabi", help="-mabi to check, with --march")
    p.add_argument(
        "--platform",
        help="Platform YAML (relative to --root) whose `core` block gives "
        "the pair",
    )
    p.add_argument(
        "--all",
        nargs="*",
        metavar="DIR",
        help="Check every platform and every profile of every profile "
        "specification found under the folders (default: --root)",
    )
    p.add_argument("--gcc", default=GCC, help="Compiler of the toolchain")
    p.add_argument(
        "--readelf",
        help="readelf of the toolchain (default: the one beside --gcc)",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Print the JSON document of the Tools instead of the text",
    )
