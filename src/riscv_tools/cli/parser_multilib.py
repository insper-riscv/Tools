"""Registra o subcomando que confere a biblioteca de um pedido."""

from typing import Any

from riscv_tools.cli.multilib_cmd import cmd_check_multilib
from riscv_tools.cli.parser_request import add_request_options
from riscv_tools.cli.parser_util import add_command


def add_multilib_commands(sub: Any) -> None:
    """Registra `check-multilib`.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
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
    add_request_options(p)
    p.add_argument(
        "--all",
        nargs="*",
        metavar="DIR",
        help="Check every platform and every profile of every profile "
        "specification found under the folders (default: --root)",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Print the JSON document of the Tools instead of the text",
    )
