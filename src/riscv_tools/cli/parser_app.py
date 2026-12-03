"""Register the commands of the JSON interface of the app."""

from typing import Any

from riscv_tools.cli.app_cmd import cmd_base, cmd_describe
from riscv_tools.cli.parser_util import add_command
from riscv_tools.cli.platform_cmd import cmd_platform
from riscv_tools.new_project import DEFAULT_SOURCE


def add_app_commands(sub: Any) -> None:
    """Register `describe`, `base` and `platform`.

    Parameters
    ----------
    sub : Any
        The subparsers of the main parser.
    """
    p = add_command(
        sub,
        cmd_describe,
        "describe",
        description="Print, in JSON, the boards, targets, profiles and "
        "peripherals of a base (--base) or of a project (--root)",
    )
    p.add_argument(
        "--base",
        help="Folder of the local base (default: RISCV_TOOLS_BASE or the "
        "cache folder)",
    )
    p.add_argument(
        "--board",
        dest="described_board",
        help="Add the pins and notes of this board",
    )
    p = add_command(
        sub,
        cmd_base,
        "base",
        description="Download and update the local copy of the Platform and "
        "the modules; prints JSON",
    )
    p.add_argument("action", choices=["status", "fetch", "update"])
    p.add_argument("--base", help="Folder of the copy")
    p.add_argument(
        "--source",
        default=DEFAULT_SOURCE,
        help="Address of the Platform repository (fetch)",
    )
    p.add_argument(
        "--no-remote",
        action="store_true",
        help="Do not ask the remote for its current commit",
    )
    _add_platform(sub)


def _add_platform(sub: Any) -> None:
    """Register `platform` and its actions.

    Parameters
    ----------
    sub : Any
        The subparsers of the main parser.
    """
    p = add_command(
        sub,
        cmd_platform,
        "platform",
        description=(
            "Write the config of a platform with its paths rebased onto the "
            "project that consumes it (sync), or read, change and check a "
            "platform.yaml in JSON (show, apply, check)"
        ),
    )
    p.add_argument(
        "action",
        choices=["sync", "show", "apply", "check"],
        help="What to do with it",
    )
    p.add_argument(
        "--platform",
        dest="platform_file",
        help="platform.yaml, relative to --root (show, apply, check)",
    )
    p.add_argument(
        "--changes",
        metavar="FILE",
        help="JSON document with the changes (apply; - reads stdin)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Do everything but write (apply)",
    )
    p.add_argument(
        "--generate",
        action="store_true",
        help="Run the generation after writing (apply)",
    )
    p.add_argument(
        "--source",
        help="Platform config.yaml (relative to --root), its extends chain "
        "is resolved (sync)",
    )
    p.add_argument(
        "--prefix",
        help="Folder of the platform repository in the consumer, put in "
        "front of the platform's paths (sync)",
    )
    p.add_argument("--output", help="File to write, relative to --root (sync)")
    p.add_argument(
        "--check",
        action="store_true",
        help="Write nothing and fail when the file is missing or differs "
        "(sync)",
    )
