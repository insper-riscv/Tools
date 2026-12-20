"""As opções de um pedido e do toolchain dele, comuns aos leitores."""

import argparse

from riscv_tools.libs_build import BUILDER
from riscv_tools.multilib import GCC


def add_request_options(parser: argparse.ArgumentParser) -> None:
    """Acrescenta as opções de um pedido `-march`/`-mabi` e do GCC.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        O leitor de um subcomando.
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
