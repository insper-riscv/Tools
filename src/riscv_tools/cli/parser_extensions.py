"""Register the `extensions` subcommand."""

from pathlib import Path
from typing import Any

from riscv_tools.cli.extensions_cmd import cmd_extensions
from riscv_tools.cli.parser_util import add_command


def add_extensions_command(sub: Any) -> None:
    """Register `extensions`.

    Parameters
    ----------
    sub : Any
        The subparsers of the main parser.
    """
    p = add_command(
        sub,
        cmd_extensions,
        "extensions",
        description=(
            "Check the files of a repository that come from the table of "
            "extensions, and rewrite them with --write"
        ),
    )
    p.add_argument(
        "--write", action="store_true", help="Rewrite the stale files"
    )
    p.add_argument(
        "--table",
        type=Path,
        help="Another table (default: the one of the package)",
    )
