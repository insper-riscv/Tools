"""Os subcomandos que falam com a placa pelo JTAG."""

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
from riscv_tools.cli.common import jtag_link, overrides_from, project_root
from riscv_tools.cli.sdram_window_args import windows_of
from riscv_tools.config_schema import (
    isa_of,
    toolchain_of,
    view,
)
from riscv_tools.config_views import (
    BootPaths,
    BootSource,
    BootWords,
    BuildDir,
    DataMemory,
    InstrOrigin,
)
from riscv_tools.quartus_program.core import DEFAULT_SEED
from riscv_tools.settings import load_config
from riscv_tools.sources import SourcesError


def cmd_write_rom(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools write-instr`.

    Escreve pelo JTAG um .mif na memória de instruções da placa já
    programada, em toda instância listada ou pelo carregador da memória
    de instruções, que também reinicia o core
    (quartus.instr_write_method).

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config e args.mif.

    Returns
    -------
    None
    """
    cfg = load_config(args.config, overrides_from(args))
    link = jtag_link(cfg)
    rom_writer.write_rom_configured(
        link, cfg, Path(args.mif), project_root(args)
    )


def cmd_zero_ram(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools zero-data`.

    Zera pelo JTAG toda a instância da memória de dados da placa já
    programada.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config.

    Returns
    -------
    None
    """
    cfg = load_config(args.config, overrides_from(args))
    link = jtag_link(cfg)
    ram_zero.zero_ram(
        link,
        ram_target.target_from_config(cfg, link),
        view(cfg, "memory", DataMemory).data_words,
    )


def cmd_console(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools console`.

    Mostra o que o programa imprime pela UART da JTAG enquanto roda, até
    ser interrompido ou por args.seconds segundos, e antes lhe envia
    args.send.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.seconds, args.send e
        args.interactive.

    Returns
    -------
    None
    """
    cfg = load_config(args.config, overrides_from(args))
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
    """Implementa `riscv-tools display`.

    Lê o registrador do display de sete segmentos da plataforma, ou o
    escreve antes quando args.value é dado, e imprime o que ele guarda.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.value e args.check.

    Returns
    -------
    None
    """
    cfg = load_config(args.config, overrides_from(args))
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
    """Lê `--range` ou `--full` do dump de uma região.

    Parameters
    ----------
    args : argparse.Namespace
        Usa args.range e args.full.
    window : Window
        A janela da região.

    Returns
    -------
    tuple of (int, int)
        O endereço em bytes do início e o comprimento em bytes.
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
    """Salva uma faixa de uma das memórias que ficam na SDRAM.

    Parameters
    ----------
    args : argparse.Namespace
        Usa args.region, args.range, args.full, args.platform e
        args.out.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    link : JtagLink
        A placa.
    """
    try:
        window = sdram_windows.window_named(windows_of(args, cfg), args.region)
        start, length = _range_of(args, window)
        data = ram_dump.dump_region(link, window, start, length, print)
    except (ValueError, sdram_windows.WindowError) as error:
        sys.exit(f"dump-data: {error}")
    ram_dump.save_region(Path(args.out), window, start, data)


def cmd_dump_ram(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools dump-data`.

    Salva pelo JTAG a memória de dados da placa já programada num .mif.
    É a instância inteira da FPGA ou, numa memória de dados na SDRAM
    (grande demais para ler toda), args.words palavras a partir de
    args.start_word.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.out, args.start_word,
        args.words, args.region, args.range, args.full e args.platform.

    Returns
    -------
    None
    """
    cfg = load_config(args.config, overrides_from(args))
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
        view(cfg, "paths", BootSource).boot_memory
        and cfg["quartus"].get("boot_memory_mif_target")
    ):
        return None
    build_dir = root / view(cfg, "paths", BuildDir).build_dir / "boot_memory"
    boot_memory.build_boot_memory(
        toolchain_of(cfg),
        view(cfg, "paths", BootPaths),
        root,
        build_dir,
        boot_memory.BootMemoryOptions(base=isa_of(cfg).base),
    )
    path = build_dir / "boot_memory.mif"
    bin_to_image.bin_to_mif(
        build_dir / "boot_memory.bin",
        path,
        depth=view(cfg, "memory", BootWords).boot_memory_words,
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
        Argumentos lidos. Usa args.root e args.select_board.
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
                overrides_from(args),
            )
        )
    except (ValueError, SourcesError) as error:
        sys.exit(f"program: {error}")
    print(f"project written to {built.folder}")


def cmd_program(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools program`.

    Compila o projeto Quartus (com o .mif embutido como init_file da
    ROM, quando dado) e programa a placa, o caminho lento de
    reconfiguração completa. `--seed`, `--generic`, `--stop-after` e
    `--compile-only` substituem os scripts `*_synth.tcl` de cada
    plataforma, e o `--board` global escolhe o cabo pelo IDCODE daquela
    placa.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.root, args.mif,
        args.project_dir, args.project_name, args.seed, args.generic,
        args.stop_after e args.compile_only.

    Returns
    -------
    None
    """
    cfg = load_config(args.config, overrides_from(args))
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
                origin=int(view(cfg, "memory", InstrOrigin).instr_origin or 0),
            )
            if args.mif
            else None
        ),
        boot_memory=_boot_init(cfg, root) if args.mif else None,
        options=options,
    )


def cmd_htif(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools htif`.

    Lê a palavra tohost ou escreve a palavra de reinício fromhost na
    placa já programada.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config e args.action ("read" ou
        "restart").

    Returns
    -------
    None
        Com args.action == "read", imprime "TOHOST=<value>".
    """
    cfg = load_config(args.config, overrides_from(args))
    link = jtag_link(cfg)

    if args.action == "read":
        print(f"TOHOST={htif.read_tohost_configured(link, cfg)}")

    else:
        htif.pulse_fromhost_configured(link, cfg)
