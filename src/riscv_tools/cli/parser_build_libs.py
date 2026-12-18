"""Register the subcommand that generates the libraries of a request."""

from typing import Any

from riscv_tools.cli.build_libs_cmd import cmd_build_libs
from riscv_tools.cli.parser_request import add_request_options
from riscv_tools.cli.parser_util import add_command
from riscv_tools.libs_build import BUILDER


def add_build_libs_command(sub: Any) -> None:
    """Register `build-libs`.

    Parameters
    ----------
    sub : Any
        The subparsers of the main parser.
    """
    p = add_command(
        sub,
        cmd_build_libs,
        "build-libs",
        description=(
            "Generate the libraries of a -march and -mabi (C, C++ or "
            "Rust) into the cache of the project"
        ),
    )
    add_request_options(p)
    p.add_argument(
        "--rust",
        action="store_true",
        help="Build core and alloc with cargo -Zbuild-std",
    )
    p.add_argument(
        "--threads",
        choices=("single", "posix"),
        default="single",
        help="Threading model of libstdc++ (C and C++ only)",
    )
    p.add_argument(
        "--pthread-include",
        help="Folder of the pthread.h of the port, with --threads posix",
    )
    p.add_argument(
        "--cache",
        help="Cache folder (default: build/libs under --root)",
    )
    p.add_argument(
        "--prefix",
        help="Toolchain folder with the .tag and .picolibc.tag files "
        "(default: the one above the bin of --gcc)",
    )
    p.add_argument(
        "--libs-build",
        default=BUILDER,
        help="Generator of the image, called with --march, --mabi, "
        "--width and --out",
    )
    p.add_argument("--rustc", default="rustc", help="Compiler of Rust")
    p.add_argument("--cargo", default="cargo", help="cargo of Rust")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Do not generate: say where the libraries are, if anywhere",
    )
    p.add_argument(
        "--print-flags",
        action="store_true",
        help="Print only the options (or RUSTFLAGS), for a script or SDK",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Print the JSON document of the Tools instead of the text",
    )
