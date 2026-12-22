"""Os subcomandos `generate-header` e `generate-golden`."""

import argparse
import sys
from pathlib import Path

from riscv_tools import (
    golden_generator,
    htif,
)
from riscv_tools.cli.common import overrides_from, project_root
from riscv_tools.cli.toolchain import spike_target
from riscv_tools.config_schema import Compilers, view
from riscv_tools.config_views import (
    DataMemory,
    HostMemory,
    IncludeDir,
    SpikeTools,
)
from riscv_tools.settings import load_config


def cmd_generate_header(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools generate-header`.

    Escreve o rv32_test.h a partir do config.yaml do projeto (veja
    htif.write_header).

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.root e args.out.

    Returns
    -------
    None
        Imprime o caminho escrito.
    """
    cfg = load_config(args.config, overrides_from(args))
    root = project_root(args)
    out_path = (
        Path(args.out)
        if args.out
        else root / view(cfg, "paths", IncludeDir).include_dir / "rv32_test.h"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)

    memory = view(cfg, "memory", HostMemory)
    htif.write_header(memory.tohost_addr, out_path, memory.fromhost_addr)
    print(f"Wrote {out_path}")


def cmd_generate_golden(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools generate-golden`.

    Roda um ELF no Spike e escreve um retrato golden em JSON de uma
    faixa de bytes da memória de dados (veja
    golden_generator.generate_golden).

    Parameters
    ----------
    args : argparse.Namespace
        Opções lidas, com config, elf, march, out e ou symbol ou os dois
        start e end (lidos com base 0), e o opcional word_bytes (4 ou 8,
        uma entrada por palavra em vez de por byte). Os endereços são
        absolutos do ELF, e memory.data_base é subtraído para que as
        chaves do golden sejam relativas à memória de dados.

    Returns
    -------
    None
        Imprime o número de entradas escritas. Sai com status 2 se
        --word-bytes é dado com um início que ele não divide.
    """
    if bool(args.symbol) == bool(args.start or args.end):
        print(
            "error: pass either --symbol, or both --start and --end (not both "
            "forms)",
            file=sys.stderr,
        )
        sys.exit(2)
    if bool(args.start) != bool(args.end):
        print(
            "error: --start and --end must be given together", file=sys.stderr
        )
        sys.exit(2)

    cfg = load_config(args.config, overrides_from(args))
    nm_bin = view(cfg, "toolchain", Compilers).nm
    elf_path = Path(args.elf)

    if args.symbol:
        addr_start, addr_end = golden_generator.symbol_range(
            nm_bin, elf_path, args.symbol
        )
    else:
        addr_start, addr_end = int(args.start, 0), int(args.end, 0)

    word_bytes = getattr(args, "word_bytes", None)
    if word_bytes:
        try:
            addr_start, addr_end = golden_generator.word_range(
                (addr_start, addr_end), word_bytes
            )
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            sys.exit(2)

    golden = golden_generator.generate_golden(
        spike_target(
            cfg, args.march, view(cfg, "emulator", SpikeTools).entry_symbol
        ),
        elf_path,
        (addr_start, addr_end),
        data_base=view(cfg, "memory", DataMemory).data_base,
        timeout_s=view(cfg, "emulator", SpikeTools).timeout_s,
    )

    unit = "bytes"
    if word_bytes:
        golden = golden_generator.group_words(golden, word_bytes)
        unit = f"{word_bytes * 8}-bit words"

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    golden_generator.write_golden_json(golden, out_path)
    print(f"Wrote {out_path} ({len(golden)} {unit})")
