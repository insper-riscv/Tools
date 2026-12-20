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
_NOTHING = "none yet: it has to be generated"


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
    if (args.threads == "posix") != (args.pthread_include is not None):
        raise ValueError("--threads posix and --pthread-include go together")


def _cache_root(args: argparse.Namespace) -> Path:
    """Name the cache folder of the command line.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    Path
        `--cache`, or `build/libs` under the root of the project.
    """
    if args.cache:
        return Path(args.cache).resolve()
    return project_root(args) / libs_build.DEFAULT_CACHE


def _resolve_c(args: argparse.Namespace) -> libs_build.Libraries:
    """Find or generate the C and C++ libraries of the request.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    libs_build.Libraries
        The key and the cache folder, if any.
    """
    request = single_request(args)
    toolchain = multilib.Toolchain(
        args.gcc, args.readelf or multilib.readelf_of(args.gcc)
    )
    prefix = (
        Path(args.prefix)
        if args.prefix
        else libs_build.toolchain_prefix(args.gcc)
    )
    cache = libs_build.Cache(_cache_root(args))
    pthread = (
        Path(args.pthread_include).resolve() if args.pthread_include else None
    )
    if args.dry_run:
        key = libs_build.key_of(
            request.march, request.abi, prefix, pthread, args.libs_build
        )
        found = libs_build.find(cache, key)
        has = pthread is None and libs_build.is_prebuilt(
            toolchain, key.march, key.mabi
        )
        return libs_build.Libraries(key, None if has else found, prebuilt=has)
    return libs_build.resolve(
        toolchain,
        prefix,
        libs_build.Request(
            request.march, request.abi, pthread, args.libs_build
        ),
        cache,
        libs_build.run_builder(args.libs_build, pthread),
    )


def _resolve_rust(args: argparse.Namespace) -> libs_build.RustLibraries:
    """Find or build `core` and `alloc` for the request.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    libs_build.RustLibraries
        The key and the cache folder, if any.
    """
    request = single_request(args)
    tools = libs_build.RustTools(args.rustc, args.cargo)
    cache = libs_build.Cache(_cache_root(args))
    if args.dry_run:
        key = libs_build.key_of_rust(tools, request.march, request.abi)
        return libs_build.RustLibraries(key, libs_build.find_rust(cache, key))
    found = libs_build.resolve_rust(tools, (request.march, request.abi), cache)
    commit = found.key.rustc.rsplit("-", 1)[-1]
    sources = tools.ask(["--print", "sysroot"]).strip()
    libs_build.write_gdbinit(
        cache.root,
        {f"/rustc/{commit}": f"{sources}/lib/rustlib/src/rust"},
    )
    return found


def _gdbinit(args: argparse.Namespace) -> str | None:
    """Name the GDB script of the cache.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    str or None
        The file, or None when nothing wrote one.
    """
    path = _cache_root(args) / "gdbinit"
    return str(path) if path.is_file() else None


def _c_data(
    args: argparse.Namespace, found: libs_build.Libraries
) -> dict[str, Any]:
    """Describe the C and C++ result for the JSON document.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.
    found : libs_build.Libraries
        The result.

    Returns
    -------
    dict of {str: Any}
        The key, the source of the libraries and the options.
    """
    return {
        "lang": "c",
        "march": found.key.march,
        "mabi": found.key.mabi,
        "width": found.key.width,
        "threads": found.key.threads,
        "picolibc_commit": found.key.picolibc_commit,
        "gcc_commit": found.key.gcc_commit,
        "source": "image" if found.prebuilt else "cache",
        "folder": None if found.folder is None else str(found.folder),
        "compile_flags": libs_build.header_flags(found),
        "link_flags": libs_build.link_flags(found),
        "gdbinit": _gdbinit(args),
        "dry_run": bool(args.dry_run),
    }


def _rust_data(
    args: argparse.Namespace, found: libs_build.RustLibraries
) -> dict[str, Any]:
    """Describe the Rust result for the JSON document.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.
    found : libs_build.RustLibraries
        The result.

    Returns
    -------
    dict of {str: Any}
        The target, the `RUSTFLAGS` and the `cargo` options.
    """
    return {
        "lang": "rust",
        "rustc": found.key.rustc,
        "target": found.target,
        "features": found.key.target.features,
        "source": "cache",
        "folder": None if found.folder is None else str(found.folder),
        "rustflags": found.rustflags(),
        "cargo_flags": found.cargo_flags(),
        "env": {"RUSTC_BOOTSTRAP": "1"} if found.cargo_flags() else {},
        "gdbinit": _gdbinit(args),
        "dry_run": bool(args.dry_run),
    }


def _data(args: argparse.Namespace) -> dict[str, Any]:
    """Resolve the request and describe the result.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    dict of {str: Any}
        The document data, of C and C++ or of Rust.
    """
    _check_options(args)
    if args.rust:
        return _rust_data(args, _resolve_rust(args))
    return _c_data(args, _resolve_c(args))


def _text(data: dict[str, Any]) -> str:
    """Write the one-line answer of the command.

    Parameters
    ----------
    data : dict of {str: Any}
        The document data.

    Returns
    -------
    str
        What was asked for and where it is.
    """
    name = (
        data["target"]
        if data["lang"] == "rust"
        else f"{data['march']}/{data['mabi']}"
    )
    where = "the image" if data["source"] == "image" else data["folder"]
    return f"{name}: {where or _NOTHING}"


def _flags(data: dict[str, Any]) -> list[str]:
    """Pick the options a script puts on the command line.

    Parameters
    ----------
    data : dict of {str: Any}
        The document data.

    Returns
    -------
    list of str
        The `RUSTFLAGS`, or the compile and link options of C and C++.
    """
    if data["lang"] == "rust":
        return data["rustflags"]
    return [*data["compile_flags"], *data["link_flags"]]


def cmd_build_libs(args: argparse.Namespace) -> None:
    """Implement `riscv-tools build-libs`.

    Reads the `-march` and `-mabi` of a profile, a platform or the
    command line. For C and C++, when the image has the library of
    exactly that variant nothing is generated; otherwise `libs-build`
    generates it into the cache. With `--rust`, `core` and `alloc` are
    always built into the cache, once for each `rustc` and target.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.march, args.mabi,
        args.platform, args.profile, args.rust, args.threads,
        args.pthread_include, args.gcc,
        args.readelf, args.prefix, args.cache, args.libs_build,
        args.rustc, args.cargo, args.dry_run, args.print_flags,
        args.root and args.json.

    Returns
    -------
    None
        Prints the result; exits with status 1 on a failure.
    """
    if args.json:
        run(_COMMAND, lambda: Reply(_data(args)))
    try:
        data = _data(args)
    except (ValueError, OSError, RuntimeError) as error:
        sys.exit(f"{_COMMAND}: {error}")
    print(" ".join(_flags(data)) if args.print_flags else _text(data))
