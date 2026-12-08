"""The subcommand that compares a Spike trace with the design's."""

import argparse
import sys
from pathlib import Path

from riscv_tools import trace_compare as tc


def cmd_trace_compare(args: argparse.Namespace) -> None:
    """Implement `riscv-tools trace-compare`.

    Reads the Spike commit log and the retirement trace of the design,
    compares them instruction by instruction and reports the first
    divergence. Doesn't touch args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: args.spike_log, args.hw_trace,
        args.hw_format, args.mask_csr, args.mask_mmio,
        args.mask_interrupts, args.strict_length and args.format.

    Returns
    -------
    None
        Prints the report and exits with status 0 (the traces agree),
        1 (they diverge) or 2 (a file is missing or malformed, or a
        mask is wrong).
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
