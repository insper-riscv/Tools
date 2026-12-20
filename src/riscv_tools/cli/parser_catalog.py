"""Registra os subcomandos do catálogo de placas."""

from typing import Any

from riscv_tools.cli.catalog_cmd import cmd_check_boards
from riscv_tools.cli.parser_util import add_command


def add_catalog_commands(sub: Any) -> None:
    """Registra os subcomandos que leem o catálogo de placas.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    """
    add_command(
        sub,
        cmd_check_boards,
        "check-boards",
        description=(
            "Check the boards, families and chips of the catalog against "
            "their schemas and against each other"
        ),
    )
