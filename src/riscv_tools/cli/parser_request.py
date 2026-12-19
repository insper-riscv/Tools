"""The options of a request and its toolchain, shared by parsers."""

import argparse

from riscv_tools.libs_build import BUILDER
from riscv_tools.multilib import GCC


def add_request_options(parser: argparse.ArgumentParser) -> None:
    """Add the options of a `-march` and `-mabi` request and its GCC.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The parser of a subcommand.
    """
    parser.add_argument("--march", help="-march of the request, with --mabi")
    parser.add_argument("--mabi", help="-mabi of the request, with --march")
    parser.add_argument(
        "--platform",
        help="Platform YAML (relative to --root) whose `core` block "
        "gives the pair",
    )
    parser.add_argument("--gcc", default=GCC, help="Compiler of the toolchain")
    parser.add_argument(
        "--readelf",
        help="readelf of the toolchain (default: the one beside --gcc)",
    )
    parser.add_argument(
        "--libs-build",
        default=BUILDER,
        help="Generator of the image, called with --march, --mabi, "
        "--width and --out",
    )
