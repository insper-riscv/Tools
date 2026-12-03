"""Register the command of the ASIC target."""

from typing import Any

from riscv_tools.cli.asic_cmd import cmd_asic
from riscv_tools.cli.parser_util import add_command


def add_asic_commands(sub: Any) -> None:
    """Register `asic`.

    Parameters
    ----------
    sub : Any
        The subparsers of the main parser.
    """
    p = add_command(
        sub,
        cmd_asic,
        "asic",
        description="Write the top, the constraints and the macro list of "
        "an ASIC platform (generate), or synthesize it in Yosys and check "
        "the netlist (check); prints JSON",
    )
    p.add_argument("action", choices=["generate", "check"])
    p.add_argument(
        "--platform",
        dest="platform_file",
        required=True,
        help="platform.yaml, relative to --root",
    )
    p.add_argument(
        "--out",
        help="Folder of the constraints, lists, netlist and report "
        "(default: build/asic/<name>)",
    )
