"""The `generate-header` and `generate-golden` subcommands."""

import argparse
import sys
from pathlib import Path

from riscv_tools import (
    golden_generator,
    htif,
)
from riscv_tools.cli.common import project_root
from riscv_tools.cli.toolchain import spike_target
from riscv_tools.settings import load_config


def cmd_generate_header(args: argparse.Namespace) -> None:
    """Implement `riscv-tools generate-header`.

    Writes rv32_test.h from the project's own config.yaml (see
    htif.write_header).

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.config, args.root, args.out.

    Returns
    -------
    None
        Prints the path written to stdout.
    """
    cfg = load_config(args.config)
    root = project_root(args)
    out_path = (
        Path(args.out)
        if args.out
        else root / cfg["paths"]["include_dir"] / "rv32_test.h"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)

    memory = cfg["memory"]
    htif.write_header(
        memory["tohost_addr"], out_path, memory.get("fromhost_addr")
    )
    print(f"Wrote {out_path}")


def cmd_generate_golden(args: argparse.Namespace) -> None:
    """Implement `riscv-tools generate-golden`.

    Runs an ELF under Spike and writes a golden JSON snapshot of a data
    memory byte range (see golden_generator.generate_golden).

    Parameters
    ----------
    args : argparse.Namespace
        Parsed options: config, elf, march, out, and either symbol or
        both start and end (parsed with base 0), and the optional
        word_bytes (4 or 8; one entry per word instead of per byte).
        Addresses are absolute
        ELF addresses; memory.data_base is subtracted so the golden keys
        are data memory-relative.

    Returns
    -------
    None
        Prints the number of entries written to stdout. Exits with
        status 2 if --word-bytes is given with a start it does not
        divide.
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

    cfg = load_config(args.config)
    nm_bin = cfg["toolchain"]["nm"]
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
        spike_target(cfg, args.march),
        elf_path,
        (addr_start, addr_end),
        data_base=cfg["memory"]["data_base"],
        timeout_s=cfg["emulator"]["timeout_s"],
    )

    unit = "bytes"
    if word_bytes:
        golden = golden_generator.group_words(golden, word_bytes)
        unit = f"{word_bytes * 8}-bit words"

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    golden_generator.write_golden_json(golden, out_path)
    print(f"Wrote {out_path} ({len(golden)} {unit})")
