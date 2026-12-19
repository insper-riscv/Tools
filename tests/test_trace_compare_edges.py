"""trace_compare: cargas, vários acessos e o fim do trace."""

from pathlib import Path

import pytest
from support import check_equal, check_is

from riscv_tools.trace_compare import (
    Masks,
    MemAccess,
    Retired,
    compare_traces,
    parse_spike_log,
)

_RV32 = "core   0: 3 0x00000000 (0x{insn}) x8  0x00000000 mem 0x00001000"
_RV64 = (
    "core   0: 3 0x0000000000000000 (0x{insn}) x8  0x0000000000000000"
    " mem 0x0000000000001000"
)
_NOP = 0x00000013


def _records(tmp_path: Path, text: str) -> list[Retired]:
    """Parse a Spike log given as text."""
    log = tmp_path / "s.log"
    log.write_text(text, encoding="utf-8")
    return parse_spike_log(log)


@pytest.mark.parametrize(
    ("line", "insn", "size"),
    [
        (_RV64, "00043403", 8),  # ld
        (_RV64, "00046403", 4),  # lwu
        (_RV32, "8000", 1),  # c.lbu
        (_RV32, "8440", 2),  # c.lh
        (_RV32, "8400", 2),  # c.lhu
        (_RV32, "4000", 4),  # c.lw
        (_RV64, "6000", 8),  # c.ld
        (_RV64, "6002", 8),  # c.ldsp
        (_RV32, "6000", 4),  # c.flw
        (_RV32, "4002", 4),  # c.lwsp
    ],
)
def test_the_size_of_a_load(
    tmp_path: Path, line: str, insn: str, size: int
) -> None:
    """Each load form gives its own number of bytes."""
    record = _records(tmp_path, line.format(insn=insn))[0]
    check_equal(record.mem.size if record.mem else None, size)


@pytest.mark.parametrize("tail", ["x8", "mem", "c8_vstart"])
def test_an_unpaired_word_at_the_end_is_ignored(
    tmp_path: Path, tail: str
) -> None:
    """A line cut short does not raise IndexError."""
    record = _records(tmp_path, f"core   0: 3 0x0 (0x00000013) {tail}")[0]
    check_is(record.rd, None)


def test_the_store_of_an_amo_is_the_access(tmp_path: Path) -> None:
    """The load does not take the place of the store."""
    record = _records(
        tmp_path,
        "core   0: 3 0x00000000 (0x00b5252f) x10 0x00000001"
        " mem 0x00001000 mem 0x00001000 0x00000002",
    )[0]
    check_equal(record.mem, MemAccess(True, 0x1000, 4, 2))


def test_any_of_the_stores_of_a_push_is_accepted(tmp_path: Path) -> None:
    """The design reports one access of the several of `cm.push`."""
    spike = _records(
        tmp_path,
        "core   0: 3 0x00000000 (0xb842) x2  0x00000ff0"
        " mem 0x00000ffc 0x00000001 mem 0x00000ff8 0x00000002",
    )
    for address, value in ((0xFFC, 1), (0xFF8, 2)):
        hw = Retired(
            0, 0, 0xB842, 2, 0xFF0, MemAccess(True, address, 4, value)
        )
        check_is(compare_traces(spike, [hw]).divergence, None)
    wrong = Retired(0, 0, 0xB842, 2, 0xFF0, MemAccess(True, 0xFF4, 4, 1))
    div = compare_traces(spike, [wrong]).divergence
    check_equal(div.field if div else "", "mem")


def test_the_spin_tail_is_not_counted_as_matched() -> None:
    """Only what the design retired is matched."""
    spike = [Retired(i, pc, _NOP) for i, pc in enumerate((0, 4, 4, 4))]
    result = compare_traces(spike, spike[:2])
    check_is(result.divergence, None)
    check_equal(result.matched, 2)


def test_trailing_records_left_out_do_not_fail_strict_length() -> None:
    """A trap after the last instruction is not an extra record."""
    spike = [Retired(0, 0, _NOP)]
    hw = [*spike, Retired(1, 4, _NOP, event="trap")]
    result = compare_traces(spike, hw, Masks(), strict_length=True)
    check_is(result.divergence, None)
    check_equal(result.hw_extra, 0)
    check_equal(result.masked, {"trap": 1})
