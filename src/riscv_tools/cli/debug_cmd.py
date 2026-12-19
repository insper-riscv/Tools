"""The `debug` and `debug-semihosting` subcommands."""

import argparse
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import yaml

from riscv_tools import debug_session
from riscv_tools.cli.common import platform_file, project_root


def _options(
    args: argparse.Namespace, root: Path, elf: Path, out_dir: Path
) -> debug_session.SessionOptions:
    """Turn the command line into the choices of the session.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed arguments of `debug`.
    root : Path
        The project root, the default folder of semihosting.
    elf : Path
        The program.
    out_dir : Path
        Where the scripts and the logs go.

    Returns
    -------
    debug_session.SessionOptions
        The choices.
    """
    folder = (root / (args.semihosting_dir or ".")).resolve()
    return debug_session.SessionOptions(
        elf=elf,
        out_dir=out_dir,
        link=debug_session.Link(
            target=args.target,
            ports=debug_session.Ports(args.jtag_port, args.gdb_port),
            irlen=args.irlen,
            spike_bin=args.spike or debug_session.default_spike(),
            adapter=Path(args.adapter).resolve() if args.adapter else None,
        ),
        semihosting_dir=None if args.no_semihosting else folder,
        load=not args.no_load,
        gdb_scripts=tuple(Path(p).resolve() for p in args.gdb_script),
    )


def _serve(
    options: debug_session.SessionOptions, target: debug_session.DebugTarget
) -> int:
    """Keep the servers up for a GDB of someone else, such as an editor.

    Parameters
    ----------
    options : debug_session.SessionOptions
        The choices of the session.
    target : debug_session.DebugTarget
        The platform.

    Returns
    -------
    int
        0 when it was interrupted, else the status of OpenOCD.
    """
    with debug_session.running(options, target) as (scripts, openocd):
        port = options.link.ports.gdb
        print(
            f"OpenOCD waits on 127.0.0.1:{port}; GDB script: "
            f"{scripts.gdb} (Ctrl-C ends)",
            flush=True,
        )
        try:
            return openocd.wait()
        except KeyboardInterrupt:
            return 0


def _debug(
    args: argparse.Namespace,
    options: debug_session.SessionOptions,
    target: debug_session.DebugTarget,
) -> int:
    """Run the session the way the command line asks.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed arguments of `debug`.
    options : debug_session.SessionOptions
        The choices of the session.
    target : debug_session.DebugTarget
        The platform.

    Returns
    -------
    int
        The exit status.
    """
    if args.files_only:
        scripts = debug_session.write_scripts(options, target)
        print(f"Wrote {scripts.openocd}\nWrote {scripts.gdb}")
        return 0
    if args.serve:
        return _serve(options, target)
    gdb = args.gdb or ("rust-gdb" if args.rust else "riscv32-unknown-elf-gdb")
    with debug_session.running(options, target) as (scripts, _):
        return debug_session.run_gdb(gdb, scripts, options.elf, tuple(args.ex))


def cmd_debug(args: argparse.Namespace) -> None:
    """Implement `riscv-tools debug`.

    Starts the reference simulator (Spike), or attaches to a JTAG server
    that already listens, then OpenOCD and GDB with the `-march` and the
    memory map of the platform, semihosting on.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed arguments of `debug`.

    Returns
    -------
    None
        Exits the process with the status of GDB, or 1 when the session
        cannot start.
    """
    root = project_root(args)
    elf = (root / args.elf).resolve()
    try:
        if not elf.is_file():
            raise ValueError(f"{elf} is not a file")
        target = debug_session.from_platform(platform_file(args, root))
        if args.march:
            target = replace(target, march=args.march)
        with tempfile.TemporaryDirectory(prefix="riscv-tools-debug-") as tmp:
            keep = args.files_only or args.out is not None
            out_dir = (
                (root / (args.out or "build/debug")).resolve()
                if keep
                else Path(tmp)
            )
            status = _debug(args, _options(args, root, elf, out_dir), target)
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as error:
        print(f"debug: {error}", file=sys.stderr)
        sys.exit(1)
    sys.exit(status)


def cmd_debug_semihosting(args: argparse.Namespace) -> None:
    """Implement `riscv-tools debug-semihosting`.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed arguments: args.out, the source folder of the crate.
    """
    folder = project_root(args) / args.out
    try:
        written = debug_session.write_rust_module(folder)
    except OSError as error:
        print(f"debug-semihosting: {error}", file=sys.stderr)
        sys.exit(1)
    print(f"Wrote {written}")
