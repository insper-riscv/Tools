"""Compare the retired instructions of Spike and of the design."""

from riscv_tools.trace_compare.compare import CompareResult, compare_traces
from riscv_tools.trace_compare.hw_trace import TraceFormatError, parse_hw_trace
from riscv_tools.trace_compare.masks import Masks, parse_csrs, parse_range
from riscv_tools.trace_compare.model import Divergence, MemAccess, Retired
from riscv_tools.trace_compare.record import record_spike
from riscv_tools.trace_compare.report import as_json, as_text
from riscv_tools.trace_compare.rvfi_trace import parse_rvfi_trace
from riscv_tools.trace_compare.spike_log import parse_spike_log

__all__ = [
    "CompareResult",
    "Divergence",
    "Masks",
    "MemAccess",
    "Retired",
    "TraceFormatError",
    "as_json",
    "as_text",
    "compare_traces",
    "parse_csrs",
    "parse_hw_trace",
    "parse_range",
    "parse_rvfi_trace",
    "parse_spike_log",
    "record_spike",
]
