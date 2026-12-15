"""The SDRAM debug backend: RAM target, JTAG helpers, sparse dump."""

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from support import check, check_equal, check_false

from riscv_tools import (
    htif,
    mem_validator,
    ram_dump,
    ram_target,
    ram_zero,
    sdram_debug,
)
from riscv_tools.jtag import JtagLink
from riscv_tools.ram_target import SdramDebugRam
from riscv_tools.sdram_debug import core as sdram_core

LINK = JtagLink(hardware_name="cable", device_name="device")


@dataclass
class FakeTcl:
    """Stands for run_tcl: records calls, answers reads from a dict."""

    memory: dict[int, int] = field(default_factory=dict[int, int])
    calls: list[tuple[Any, ...]] = field(default_factory=list[tuple[Any, ...]])

    def __call__(self, _link: JtagLink, script: str, *args: Any) -> Any:
        """Record the call and answer it like the script would."""
        self.calls.append((script, *args))
        stdout = ""
        if args[0] == "read":
            first, count = int(args[1]), int(args[2])
            stdout = "WORDS=" + " ".join(
                str(self.memory.get(first + i, 0)) for i in range(count)
            )
        return type("Completed", (), {"stdout": stdout})()


@pytest.fixture(name="fake")
def _fake_fixture(monkeypatch: pytest.MonkeyPatch) -> FakeTcl:
    """Fake."""
    tcl = FakeTcl({0x10: 7, 0x11: 8, 0x12: 9, 0x40: 1})
    monkeypatch.setattr(sdram_core, "run_tcl", tcl)
    return tcl


def test_target_from_config() -> None:
    """Target from config."""
    check_equal(
        ram_target.target_from_config({"quartus": {"data_mem_instance": 2}}), 2
    )
    cfg = {"quartus": {"data_backend": "ismce", "data_mem_instance": 3}}
    check_equal(ram_target.target_from_config(cfg), 3)
    cfg = {
        "quartus": {"data_backend": "sdram_debug", "data_mem_instance": None}
    }
    check_equal(ram_target.target_from_config(cfg), SdramDebugRam())
    with pytest.raises(ValueError):
        ram_target.target_from_config({"quartus": {"data_backend": "usb"}})


def test_reads_and_writes_go_to_the_debug_port(fake: FakeTcl) -> None:
    """Reads and writes go to the debug port."""
    check_equal(sdram_debug.read_words(LINK, 0x10, 3), [7, 8, 9])
    sdram_debug.write_word(LINK, 0x20, 5)
    sdram_debug.write_word(LINK, 0x21, 6, 0b0101)
    sdram_debug.fill(LINK, 0x100, 64, 0)
    check_equal(
        fake.calls,
        [
            ("sdram_dbg.tcl", "read", 0x10, 3),
            ("sdram_dbg.tcl", "write", 0x20, 5, 0xF),
            ("sdram_dbg.tcl", "write", 0x21, 6, 0b0101),
            ("sdram_dbg.tcl", "fill", 0x100, 64, 0),
        ],
    )


def test_a_missing_reply_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing reply is an error."""
    reply = SimpleNamespace(stdout="oops")

    def run_tcl(*_args: object, **_kw: object) -> SimpleNamespace:
        return reply

    monkeypatch.setattr(sdram_core, "run_tcl", run_tcl)
    with pytest.raises(RuntimeError, match="no WORDS= line"):
        sdram_debug.read_words(LINK, 0)


def test_tohost_and_fromhost_use_the_target(fake: FakeTcl) -> None:
    # byte address 0x40 above a RAM base of 0: word offset 0x10
    """Tohost and fromhost use the target."""
    check_equal(
        htif.read_tohost(LINK, SdramDebugRam(), 0x40000000, 0x40000040), 7
    )
    htif.pulse_fromhost(LINK, SdramDebugRam(), 0x40000000, 0x40000080)
    check_equal(
        fake.calls,
        [
            ("sdram_dbg.tcl", "read", 0x10, 1),
            ("sdram_dbg.tcl", "write", 0x20, 1, 0xF),
        ],
    )


def test_tohost_is_cleared_before_a_test(fake: FakeTcl) -> None:
    """Both words of tohost are cleared before a test."""
    htif.clear_tohost(LINK, SdramDebugRam(), 0x40000000, 0x40000040)
    check_equal(
        fake.calls,
        [
            ("sdram_dbg.tcl", "write", 0x10, 0, 0xF),
            ("sdram_dbg.tcl", "write", 0x11, 0, 0xF),
        ],
    )


def test_zero_ram_fills_the_sdram(fake: FakeTcl) -> None:
    """Zero ram fills the sdram."""
    ram_zero.zero_ram(LINK, SdramDebugRam(), 1 << 24)
    check_equal(fake.calls, [("sdram_dbg.tcl", "fill", 0, 1 << 24, 0)])


@pytest.mark.usefixtures("fake")
def test_a_dump_of_the_sdram_needs_the_words(tmp_path: Path) -> None:
    """A dump of the sdram needs the words."""
    with pytest.raises(ValueError, match="too big to dump whole"):
        ram_dump.dump_ram(LINK, SdramDebugRam(), tmp_path / "x.mif")


def test_a_sparse_dump_reads_runs_and_parses_back(
    fake: FakeTcl, tmp_path: Path
) -> None:
    """A sparse dump reads runs and parses back."""
    out = tmp_path / "dump.mif"
    ram_dump.dump_ram(
        LINK, SdramDebugRam(), out, [0x12, 0x10, 0x11, 0x40, 0x10]
    )
    # two runs: 0x10..0x12 and 0x40
    check_equal(
        fake.calls,
        [
            ("sdram_dbg.tcl", "read", 0x10, 3),
            ("sdram_dbg.tcl", "read", 0x40, 1),
        ],
    )
    check_equal(
        mem_validator.parse_mif_words(out),
        {
            0x10: 7,
            0x11: 8,
            0x12: 9,
            0x40: 1,
        },
    )


def test_the_golden_names_the_words_to_dump(tmp_path: Path) -> None:
    """The golden names the words to dump."""
    golden = tmp_path / "golden.json"
    golden.write_text(
        '{"0x00000010": 1, "0x00000011": 2, "0x00000044": 3, "0x00000045": 4}'
    )
    check_equal(mem_validator.golden_word_offsets(golden), [4, 0x11])


def test_a_sparse_dump_compares_with_a_golden(
    fake: FakeTcl, tmp_path: Path
) -> None:
    """A sparse dump compares with a golden."""
    fake.memory = {4: 0x04030201}
    golden = tmp_path / "golden.json"
    golden.write_text(
        '{"0x00000010": 1, "0x00000011": 2, "0x00000012": 3, "0x00000013": 4}'
    )
    out = tmp_path / "dump.mif"
    ram_dump.dump_ram(
        LINK, SdramDebugRam(), out, mem_validator.golden_word_offsets(golden)
    )
    check(mem_validator.compare(out, golden))
    golden.write_text('{"0x00000010": 9}')
    check_false(mem_validator.compare(out, golden))
