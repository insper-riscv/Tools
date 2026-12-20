"""O subcomando que compara um trace do Spike com o do projeto."""

import argparse
import sys
from pathlib import Path

from riscv_tools import trace_compare as tc


def cmd_trace_compare(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools trace-compare`.

    Lê o log de commits do Spike e o trace de retirada do projeto, os
    compara instrução por instrução e relata a primeira divergência. Não
    mexe em args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com args.spike_log, args.hw_trace,
        args.hw_format, args.mask_csr, args.mask_mmio,
        args.mask_interrupts, args.strict_length e args.format.

    Returns
    -------
    None
        Imprime o relatório e sai com status 0 (os traces concordam), 1
        (divergem) ou 2 (um arquivo falta ou está malformado, ou uma
        máscara está errada).
    """
    try:
        masks = tc.Masks(
            csrs=tc.parse_csrs(args.mask_csr or ""),
            mmio=tuple(tc.parse_range(text) for text in args.mask_mmio),
            interrupts=args.mask_interrupts,
        )
        spike = tc.parse_spike_log(Path(args.spike_log), args.hart)
        parse = (
            tc.parse_rvfi_trace
            if args.hw_format == "rvfi"
            else tc.parse_hw_trace
        )
        hw = parse(Path(args.hw_trace))
    except (OSError, ValueError) as err:
        print(f"trace-compare: {err}", file=sys.stderr)
        sys.exit(2)
    if not spike:
        print("trace-compare: no commit in the Spike log", file=sys.stderr)
        sys.exit(2)
    result = tc.compare_traces(spike, hw, masks, args.strict_length)
    print(tc.as_json(result) if args.format == "json" else tc.as_text(result))
    sys.exit(1 if result.divergence else 0)
