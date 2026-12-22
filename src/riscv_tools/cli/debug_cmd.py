"""Os subcomandos `debug` e `debug-semihosting`."""

import argparse
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import yaml

from riscv_tools import debug_session
from riscv_tools.cli.common import overrides_from, platform_file, project_root


def _options(
    args: argparse.Namespace, root: Path, elf: Path, out_dir: Path
) -> debug_session.SessionOptions:
    """Transforma a linha de comando nas escolhas da sessão.

    Parameters
    ----------
    args : argparse.Namespace
        Os argumentos de `debug`.
    root : Path
        A raiz do projeto, pasta padrão do semihosting.
    elf : Path
        O programa.
    out_dir : Path
        Onde ficam os scripts e os logs.

    Returns
    -------
    debug_session.SessionOptions
        As escolhas.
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
            adapter=(root / args.adapter).resolve() if args.adapter else None,
        ),
        semihosting_dir=None if args.no_semihosting else folder,
        load=not args.no_load,
        gdb_scripts=tuple((root / p).resolve() for p in args.gdb_script),
    )


def _serve(
    options: debug_session.SessionOptions, target: debug_session.DebugTarget
) -> int:
    """Mantém os servidores no ar para um GDB de outro, como um editor.

    Parameters
    ----------
    options : debug_session.SessionOptions
        As escolhas da sessão.
    target : debug_session.DebugTarget
        A plataforma.

    Returns
    -------
    int
        0 quando interrompido; senão o status do OpenOCD.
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
    """Roda a sessão do jeito que a linha de comando pede.

    Parameters
    ----------
    args : argparse.Namespace
        Os argumentos de `debug`.
    options : debug_session.SessionOptions
        As escolhas da sessão.
    target : debug_session.DebugTarget
        A plataforma.

    Returns
    -------
    int
        O status do GDB; quando ele é 0, o status com que o programa
        terminou, se terminou.
    """
    if args.files_only:
        scripts = debug_session.write_scripts(options, target)
        print(f"Wrote {scripts.openocd}\nWrote {scripts.gdb}")
        return 0
    if args.serve:
        return _serve(options, target)
    gdb = args.gdb or ("rust-gdb" if args.rust else "riscv32-unknown-elf-gdb")
    with debug_session.running(options, target) as (scripts, _):
        status = debug_session.run_gdb(
            gdb, scripts, options.elf, tuple(args.ex)
        )
    # Lido com os servidores parados, quando o log está completo.
    program = debug_session.program_status(options.out_dir / "openocd.log")
    if status or not program:
        return status
    print(f"debug: the program exited with status {program}", file=sys.stderr)
    return program


def cmd_debug(args: argparse.Namespace) -> None:
    """Executa o `riscv-tools debug`.

    Inicia o simulador de referência (Spike), ou liga-se a um servidor
    JTAG que já escuta, depois o OpenOCD e o GDB com o `-march` e o mapa
    de memória da plataforma, com semihosting.

    Parameters
    ----------
    args : argparse.Namespace
        Os argumentos de `debug`.

    Returns
    -------
    None
        Encerra o processo com o status do GDB ou, quando ele é 0, com o
        do programa; 1 quando a sessão não sobe.
    """
    root = project_root(args)
    elf = (root / args.elf).resolve()
    try:
        if not elf.is_file():
            raise ValueError(f"{elf} is not a file")
        target = debug_session.from_platform(
            platform_file(args, root), overrides_from(args)
        )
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
    """Executa o `riscv-tools debug-semihosting`.

    Parameters
    ----------
    args : argparse.Namespace
        Os argumentos: `args.out`, a pasta de fontes do crate.
    """
    folder = project_root(args) / args.out
    try:
        written = debug_session.write_rust_module(folder)
    except OSError as error:
        print(f"debug-semihosting: {error}", file=sys.stderr)
        sys.exit(1)
    print(f"Wrote {written}")
