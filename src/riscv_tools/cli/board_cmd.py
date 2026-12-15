"""The subcommands that talk to the board over JTAG."""

import argparse
import sys
from pathlib import Path
from typing import Any

from riscv_tools import (
    bin_to_image,
    board_generate,
    boot_memory,
    htif,
    instruction_images,
    quartus_program,
    ram_dump,
    ram_target,
    ram_zero,
    rom_writer,
    sdram_windows,
    uart_console,
)
from riscv_tools import display as display_mod
from riscv_tools.cli.common import jtag_link, project_root
from riscv_tools.cli.sdram_window_args import windows_of
from riscv_tools.quartus_program.core import DEFAULT_SEED
from riscv_tools.settings import load_config
from riscv_tools.sources import SourcesError


def cmd_write_rom(args: argparse.Namespace) -> None:
    """Implement `riscv-tools write-instr`.

    JTAG-writes a .mif into the instruction memory of the
    already-programmed board: into every instance listed, or through the
    instruction memory loader, which also restarts the core
    (quartus.instr_write_method).

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config, args.mif.

    Returns
    -------
    None
    """
    cfg = load_config(args.config)
    link = jtag_link(cfg)
    rom_writer.write_rom_configured(
        link, cfg, Path(args.mif), project_root(args)
    )


def cmd_zero_ram(args: argparse.Namespace) -> None:
    """Implement `riscv-tools zero-data`.

    JTAG-clears the whole data memory instance of the already-programmed
    board.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config.

    Returns
    -------
    None
    """
    cfg = load_config(args.config)
    link = jtag_link(cfg)
    ram_zero.zero_ram(
        link,
        ram_target.target_from_config(cfg, link),
        cfg["memory"]["data_words"],
    )


def cmd_console(args: argparse.Namespace) -> None:
    """Implement `riscv-tools console`.

    Shows what the program prints through the JTAG UART while it runs,
    until interrupted or for args.seconds seconds, and gives it
    args.send first.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config, args.seconds,
        args.send, args.interactive.

    Returns
    -------
    None
    """
    cfg = load_config(args.config)
    link = jtag_link(cfg)

    def show(chunk: bytes) -> None:
        sys.stdout.buffer.write(chunk)
        sys.stdout.buffer.flush()

    uart_console.read_console(
        link,
        show,
        seconds=args.seconds,
        send=args.send.encode(),
        typed=sys.stdin if args.interactive else None,
    )


def cmd_display(args: argparse.Namespace) -> None:
    """Implement `riscv-tools display`.

    Reads the seven-segment display register of the platform, or writes
    it first when args.value is given, and prints what it holds.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config, args.value, args.check.

    Returns
    -------
    None
    """
    cfg = load_config(args.config)
    link = jtag_link(cfg)
    if args.check:
        bad = display_mod.check_display(link, args.check)
        print(f"{args.check} writes read back, {bad} differences")
        if bad:
            sys.exit(1)
        return
    if args.value is None:
        value = display_mod.read_display(link)
    else:
        value = display_mod.write_display(link, int(args.value, 16))
    print(f"{value:06x}")


def _range_of(args: argparse.Namespace, window: Any) -> tuple[int, int]:
    """Read `--range` or `--full` of a region dump.

    Parameters
    ----------
    args : argparse.Namespace
        Uses args.range and args.full.
    window : Window
        The window of the region.

    Returns
    -------
    tuple of (int, int)
        The byte address of the start and the length in bytes.
    """
    if args.full == (args.range is not None):
        sys.exit("dump-data: give exactly one of --range and --full")
    if args.full:
        return window.base, window.size
    start, _, length = args.range.partition(":")
    return int(start, 0), int(length, 0)


def _dump_region(
    args: argparse.Namespace, cfg: dict[str, Any], link: Any
) -> None:
    """Dump a range of one of the memories that sit in the SDRAM.

    Parameters
    ----------
    args : argparse.Namespace
        Uses args.region, args.range, args.full, args.platform and
        args.out.
    cfg : dict of {str: Any}
        The merged project config.
    link : JtagLink
        The board.
    """
    try:
        window = sdram_windows.window_named(windows_of(args, cfg), args.region)
        start, length = _range_of(args, window)
        data = ram_dump.dump_region(link, window, start, length, print)
    except (ValueError, sdram_windows.WindowError) as error:
        sys.exit(f"dump-data: {error}")
    ram_dump.save_region(Path(args.out), window, start, data)


def cmd_dump_ram(args: argparse.Namespace) -> None:
    """Implement `riscv-tools dump-data`.

    JTAG-saves the data memory of the already-programmed board to a
    .mif: the whole data memory instance of the FPGA, or, for a data
    memory in the SDRAM (too big to read whole), the args.words words
    from args.start_word.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config, args.out,
        args.start_word, args.words, args.region, args.range, args.full
        and args.platform.

    Returns
    -------
    None
    """
    cfg = load_config(args.config)
    link = jtag_link(cfg)
    if args.region is not None:
        _dump_region(args, cfg, link)
        return
    words = None
    if args.words is not None:
        words = list(range(args.start_word, args.start_word + args.words))
    ram_dump.dump_ram(
        link, ram_target.target_from_config(cfg, link), Path(args.out), words
    )


def _boot_init(
    cfg: dict[str, Any], root: Path
) -> quartus_program.MifInit | None:
    """Compila o BOOT_MEMORY e devolve a imagem a embutir.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    root : Path
        A raiz do projeto.

    Returns
    -------
    MifInit or None
        A imagem do BOOT_MEMORY, ou `None` num projeto sem a divisão
        BOOT_MEMORY/instruction memory/data memory.
    """
    if not (
        cfg.get("paths", {}).get("boot_memory")
        and cfg["quartus"].get("boot_memory_mif_target")
    ):
        return None
    build_dir = root / cfg["paths"]["build_dir"] / "boot_memory"
    boot_memory.build_boot_memory(
        cfg["toolchain"],
        cfg["paths"],
        root,
        build_dir,
        boot_memory.BootMemoryOptions(base=cfg["isa"]["base"]),
    )
    path = build_dir / "boot_memory.mif"
    bin_to_image.bin_to_mif(
        build_dir / "boot_memory.bin",
        path,
        depth=cfg["memory"]["boot_memory_words"],
    )
    return quartus_program.MifInit(
        target=cfg["quartus"]["boot_memory_mif_target"], path=path
    )


def _cable(
    cfg: dict[str, Any], options: quartus_program.CompileOptions
) -> str:
    """Escolhe o cabo de programação.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração do projeto.
    options : CompileOptions
        As opções; sem programar não há cabo.

    Returns
    -------
    str
        O nome do cabo, ou vazio quando a placa não é programada. A
        escolha é a do `jtag_link`, que obedece a `--board`,
        `--board-id` e `--cable` globais.
    """
    if not options.programs:
        return ""
    return jtag_link(cfg).hardware_name


def _generate_project(
    args: argparse.Namespace,
    generate: dict[str, Any],
    options: quartus_program.CompileOptions,
) -> None:
    """Escreve o projeto gerado da plataforma antes de compilá-lo.

    É o mesmo caminho do `board generate` (a placa vem do `--board`
    global ou do `platform.yaml`), de modo que o `program` nunca compila
    um arquivo de projeto escrito à mão.

    Parameters
    ----------
    args : argparse.Namespace
        Uses args.root and args.select_board.
    generate : dict of {str: Any}
        A chave `quartus.generate` da configuração.
    options : CompileOptions
        As opções de compilação, de onde vem a semente.
    """
    seed = DEFAULT_SEED if options.seed is None else options.seed
    try:
        built = board_generate.build(
            board_generate.request_from_config(
                project_root(args),
                generate,
                getattr(args, "select_board", None),
                seed,
            )
        )
    except (ValueError, SourcesError) as error:
        sys.exit(f"program: {error}")
    print(f"project written to {built.folder}")


def cmd_program(args: argparse.Namespace) -> None:
    """Implement `riscv-tools program`.

    Compiles the Quartus project (with the .mif baked in as the ROM's
    init_file, when given) and programs the board, the slow "full
    reconfigure" path. `--seed`, `--generic`, `--stop-after` and
    `--compile-only` replace the per-platform `*_synth.tcl` scripts; the
    global `--board` picks the cable by the IDCODE of that board.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config, args.root, args.mif,
        args.project_dir, args.project_name, args.seed, args.generic,
        args.stop_after, args.compile_only.

    Returns
    -------
    None
    """
    cfg = load_config(args.config)
    root = project_root(args)
    options = quartus_program.CompileOptions(
        seed=args.seed,
        generics=quartus_program.parse_generics(args.generic),
        stop_after=args.stop_after,
        compile_only=args.compile_only,
    )
    if args.mif is None and options.programs:
        sys.exit(
            "program: the .mif is required unless --compile-only or "
            "--stop-after is given"
        )
    quartus = cfg["quartus"]
    if quartus.get("generate"):
        _generate_project(args, quartus["generate"], options)
    name = args.project_name or quartus["project_name"]
    sof = (
        f"output_files/{name}.sof"
        if args.project_name
        else quartus["sof_file"]
    )
    quartus_program.full_reconfigure(
        project=quartus_program.QuartusProject(
            hardware_name=_cable(cfg, options),
            project_dir=root / (args.project_dir or quartus["project_dir"]),
            project_name=name,
            sof_file=sof,
            stale_cache_dirs=quartus["stale_cache_dirs"],
        ),
        rom=(
            quartus_program.MifInit(
                target=quartus["instr_mif_target"],
                path=Path(args.mif),
                emulated=tuple(instruction_images.emulated_of(cfg)),
                origin=int(cfg.get("memory", {}).get("instr_origin") or 0),
            )
            if args.mif
            else None
        ),
        boot_memory=_boot_init(cfg, root) if args.mif else None,
        options=options,
    )


def cmd_htif(args: argparse.Namespace) -> None:
    """Implement `riscv-tools htif`.

    Reads the tohost word, or writes the fromhost restart word, on the
    already-programmed board.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config, args.action ("read"
        or "restart").

    Returns
    -------
    None
        For args.action == "read", prints "TOHOST=<value>" to
        stdout.
    """
    cfg = load_config(args.config)
    link = jtag_link(cfg)

    if args.action == "read":
        print(f"TOHOST={htif.read_tohost_configured(link, cfg)}")

    else:
        htif.pulse_fromhost_configured(link, cfg)
