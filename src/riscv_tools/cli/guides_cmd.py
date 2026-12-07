"""The subcommand that checks a repository against the guides."""

import argparse
import sys

from riscv_tools import guides
from riscv_tools.cli.common import project_root


def cmd_check_guides(args: argparse.Namespace) -> None:
    """Implement `riscv-tools check-guides`.

    Runs the tools of each guide over the languages the repository has
    and reports one line for each violation. Doesn't touch args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.lang, args.format, args.fix,
        args.list and args.root.

    Returns
    -------
    None
        Prints the report and exits with status 0 (clean), 1
        (violations), 2 (wrong use, bad configuration or no `.git`) or
        3 (a tool is missing from the image).
    """
    names = args.lang.split(",") if args.lang else None
    report = guides.check_guides(
        project_root(args), names, fix=args.fix, only_list=args.list
    )
    if args.list:
        for language, tools in report.tools.items():
            print(f"{language}: {', '.join(tools)}")
    if report.packaged:
        print(
            "check-guides: using the copy of the guides in the package",
            file=sys.stderr,
        )
    text = report.as_json() if args.format == "json" else report.as_text()
    if text:
        print(text, file=sys.stderr if report.status else sys.stdout)
    sys.exit(report.status)
