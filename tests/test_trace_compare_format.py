"""trace_compare: o `mem` do trace do projeto é conferido."""

from pathlib import Path

import pytest

from riscv_tools.trace_compare import TraceFormatError, parse_hw_trace


@pytest.mark.parametrize(
    "mem",
    [
        "1",
        '[{"op": "w"}]',
        '{"addr": 4}',
        '{"op": "x", "addr": 4}',
        '{"op": "W", "addr": 4}',
    ],
)
def test_a_bad_mem_of_the_design_names_the_line(
    tmp_path: Path, mem: str
) -> None:
    """`mem` tem de ser um objeto com `op` "r" ou "w"."""
    trace = tmp_path / "hw.jsonl"
    trace.write_text(f'{{"pc": 0, "insn": 19, "mem": {mem}}}\n')
    with pytest.raises(TraceFormatError, match="line 1"):
        parse_hw_trace(trace)
