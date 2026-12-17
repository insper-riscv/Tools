"""The subcommand that generates the libraries a request links with."""

import argparse
import sys
from pathlib import Path
from typing import Any

from riscv_tools import libs_build, multilib
from riscv_tools.app_api.envelope import Reply, run
from riscv_tools.cli.common import project_root
from riscv_tools.cli.multilib_cmd import single_request

_COMMAND = "build-libs"
DEFAULT_CACHE = Path("build") / "libs"


def _check_options(args: argparse.Namespace) -> None:
    """Refuse a command line that gives none or two requests.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Raises
    ------
    ValueError
        The options are not one of the modes.
    """
    pair = args.march is not None or args.mabi is not None
    modes = pair + (args.platform is not None)
    modes += args.profile is not None and args.platform is None
    if modes != 1:
        raise ValueError(
            "give one of: --march with --mabi, --platform, or the "
            "global --profile"
        )
    if pair and (args.march is None or args.mabi is None):
        raise ValueError("--march and --mabi go together")


def _resolve(args: argparse.Namespace) -> libs_build.Libraries:
    """Find or generate the libraries of the command-line request.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    libs_build.Libraries
        The key and the cache folder, if any.
    """
    _check_options(args)
    request = single_request(args)
    toolchain = multilib.Toolchain(
        args.gcc, args.readelf or multilib.readelf_of(args.gcc)
    )
    prefix = (
        Path(args.prefix)
        if args.prefix
        else libs_build.toolchain_prefix(args.gcc)
    )
    cache = libs_build.Cache(
        Path(args.cache) if args.cache else project_root(args) / DEFAULT_CACHE
    )
    key = libs_build.key_of(request.march, request.abi, prefix)
    if args.dry_run:
        found = cache.lookup(key)
        has = libs_build.is_prebuilt(toolchain, key.march, key.mabi)
        return libs_build.Libraries(key, None if has else found, prebuilt=has)
    return libs_build.resolve(
        toolchain,
        prefix,
        (request.march, request.abi),
        cache,
        libs_build.run_builder(args.libs_build),
    )


def _data(
    args: argparse.Namespace, found: libs_build.Libraries
) -> dict[str, Any]:
    """Describe the result for the JSON document.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.
    found : libs_build.Libraries
        The result.

    Returns
    -------
    dict of {str: Any}
        The key, the source of the libraries and the link options.
    """
    return {
        "march": found.key.march,
        "mabi": found.key.mabi,
        "width": found.key.width,
        "picolibc_commit": found.key.picolibc_commit,
        "gcc_commit": found.key.gcc_commit,
        "source": "image" if found.prebuilt else "cache",
        "folder": None if found.folder is None else str(found.folder),
        "link_flags": libs_build.link_flags(found),
        "dry_run": bool(args.dry_run),
    }


def cmd_build_libs(args: argparse.Namespace) -> None:
    """Implement `riscv-tools build-libs`.

    Reads the `-march` and `-mabi` of a profile, a platform or the
    command line. When the image has a library of exactly that variant
    nothing is generated; otherwise `libs-build` generates it into the
    cache, once for each key, and the command prints the link options.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.march, args.mabi,
        args.platform, args.profile, args.gcc, args.readelf,
        args.prefix, args.cache, args.libs_build, args.dry_run,
        args.print_link_flags, args.root and args.json.

    Returns
    -------
    None
        Prints the result; exits with status 1 on a failure.
    """
    if args.json:
        run(_COMMAND, lambda: Reply(_data(args, _resolve(args))))
    try:
        found = _resolve(args)
    except (ValueError, OSError, RuntimeError) as error:
        sys.exit(f"{_COMMAND}: {error}")
    if args.print_link_flags:
        print(" ".join(libs_build.link_flags(found)))
        return
    where = "the image" if found.prebuilt else str(found.folder)
    if args.dry_run and not found.prebuilt and found.folder is None:
        where = "none yet: libs-build has to generate it"
    print(f"{found.key.march}/{found.key.mabi}: {where}")
