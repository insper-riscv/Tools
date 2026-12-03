"""orchestrator.recovery: a stuck core escalates to a reprogram."""

from pathlib import Path
from typing import Any, cast

import pytest
from support import check_equal

from riscv_tools.orchestrator import recovery

CFG: dict[str, Any] = {
    "quartus": {"sof_file": "x.sof", "program_wait_seconds": 0}
}
ENTRY: dict[str, Any] = {"name": "t", "timeout_s": 1}


def test_a_stuck_core_is_reprogrammed_and_the_test_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two JTAG tries time out and the reprogram revives the core."""
    calls: list[str] = []

    def run(*_: object) -> int:
        calls.append("run")
        if "program" not in calls:
            raise TimeoutError("stuck")
        return 1

    def program(**_: object) -> None:
        calls.append("program")

    monkeypatch.setattr(recovery, "run_test_via_jtag", run)
    monkeypatch.setattr(recovery.quartus_program, "program_only", program)
    link = cast(Any, type("Link", (), {"hardware_name": "cable"})())
    value = recovery.run_with_recovery(CFG, link, ENTRY, Path(), Path())
    check_equal(value, 1)
    check_equal(calls, ["run", "run", "program", "run"])
