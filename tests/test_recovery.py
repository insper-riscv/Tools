"""orchestrator.recovery: um núcleo travado leva à reprogramação."""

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
    """Duas tentativas JTAG estouram e reprogramar revive o núcleo."""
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


def _without_a_sof(
    monkeypatch: pytest.MonkeyPatch, reads: list[int], timeout_s: float
) -> int | None:
    """Roda os níveis até recompilar, com estas leituras de tohost."""

    def read(*_: object) -> int:
        return reads.pop(0) if len(reads) > 1 else reads[0]

    def missing(**_: object) -> None:
        raise FileNotFoundError("x.sof")

    def stuck(*_: object) -> None:
        return None

    monkeypatch.setattr(recovery, "run_test_via_jtag", stuck)
    monkeypatch.setattr(recovery, "full_reconfigure_entry", stuck)
    monkeypatch.setattr(recovery.quartus_program, "program_only", missing)
    monkeypatch.setattr(recovery.htif, "read_tohost_configured", read)
    cfg: dict[str, Any] = {
        "quartus": {**CFG["quartus"], "poll_interval_seconds": 0}
    }
    entry = {**ENTRY, "timeout_s": timeout_s}
    link = cast(Any, type("Link", (), {"hardware_name": "cable"})())
    return recovery.run_with_recovery(cfg, link, entry, Path(), Path())


def test_a_recompiled_test_is_polled_until_it_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O nível 3 espera o resultado pelo tempo da entrada."""
    check_equal(_without_a_sof(monkeypatch, [0, 0, 1], 1), 1)


def test_a_recompiled_test_that_never_ends_is_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Um tohost que fica em zero não é resultado."""
    check_equal(_without_a_sof(monkeypatch, [0], 0.05), None)
