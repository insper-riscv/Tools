"""The subcommand that checks a repository against the guides."""

import argparse
import sys

from riscv_tools import guides
from riscv_tools.cli.common import project_root


def _print_tools(tools: dict[str, list[str]]) -> None:
    """Print one line for each language with its tools."""
    for language, names in tools.items():
        print(f"{language}: {', '.join(names)}")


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
        3 (a tool is missing from the image). With `--format json` the
        report is the only text printed.
    """
    names = args.lang.split(",") if args.lang else None
    report = guides.check_guides(
        project_root(args), names, fix=args.fix, only_list=args.list
    )
    as_json = args.format == "json"
    if args.list and not as_json:
        _print_tools(report.tools)
    if report.packaged and not as_json:
        print(
            "check-guides: using the copy of the guides in the package",
            file=sys.stderr,
        )
    text = report.as_json() if as_json else report.as_text()
    if text:
        print(text, file=sys.stderr if report.status else sys.stdout)
    sys.exit(report.status)
