"""run_suite: o display segue o número de cada programa, se pedido."""

import json
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
from support import check_equal

from riscv_tools import display
from riscv_tools.jtag import JtagLink
from riscv_tools.orchestrator import context, suite
from riscv_tools.orchestrator.failure import NeedsHumanInterventionError


@pytest.mark.parametrize(
    "enabled, expected",
    [
        (True, [0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7, 0x8, 0x9, 0x10, 0x11]),
        (False, []),
    ],
)
def test_display_shows_the_number_of_each_program(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    enabled: bool,
    expected: list[int],
) -> None:
    """O display mostra o número de cada programa."""
    writes: list[int] = []

    def write_display(_link: object, value: int) -> None:
        writes.append(value)

    flags: list[bool] = []

    def write_fail(_link: object, failed: bool) -> bool:
        flags.append(failed)
        return failed

    def run_one(
        _ctx: object,
        entry: dict[str, str],
        **_k: object,
    ) -> bool:
        return entry["name"] != "t3"

    monkeypatch.setattr(display, "write_display", write_display)
    monkeypatch.setattr(display, "write_fail", write_fail)
    monkeypatch.setattr(suite, "run_one", run_one)
    # onze programas, pois o 10º e o 11º distinguem decimal de
    # hexadecimal
    manifest = [{"name": f"t{n}"} for n in range(1, 12)]
    cfg: dict[str, Any] = {"orchestrator": {"board_display": enabled}}
    ctx = context.RunContext(
        cfg, cast(JtagLink, None), tmp_path, tmp_path, tmp_path
    )
    suite.run_suite(ctx, manifest, context.SuiteOptions(reconfigure=False))
    check_equal(writes, expected)
    # limpo no começo e depois marcado pelo único programa que falha
    check_equal(flags, [False, True] if enabled else [])


JTAG_DOWN = "Error (209014): CONF_DONE pin failed to go high"


@pytest.mark.parametrize("failing", ["write_display", "write_fail"])
def test_a_dead_cable_at_the_display_stops_gracefully(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    failing: str,
) -> None:
    """Uma escrita no display que perde o cabo para a suíte."""

    def write(_link: object, value: object) -> None:
        if value is not False:
            raise subprocess.CalledProcessError(1, "quartus_stp", JTAG_DOWN)

    def nothing(_link: object, _value: object) -> None:
        return None

    def failed_run(*_args: object, **_options: object) -> bool:
        return False

    def classify(exc: subprocess.CalledProcessError) -> None:
        raise NeedsHumanInterventionError(str(exc.output))

    monkeypatch.setattr(display, "write_display", nothing)
    monkeypatch.setattr(display, "write_fail", nothing)
    monkeypatch.setattr(display, failing, write)
    monkeypatch.setattr(suite, "raise_if_hardware_failure", classify)
    monkeypatch.setattr(suite, "run_one", failed_run)
    cfg: dict[str, Any] = {"orchestrator": {"board_display": True}}
    ctx = context.RunContext(
        cfg, cast(JtagLink, None), tmp_path, tmp_path, tmp_path
    )
    saved = tmp_path / "results.json"
    results = suite.run_suite(
        ctx,
        [{"name": "t1"}, {"name": "t2"}],
        context.SuiteOptions(reconfigure=False, results_path=saved),
    )
    done = {} if failing == "write_display" else {"t1": False}
    check_equal(results, done, "results")
    check_equal(json.loads(saved.read_text()), done, "saved")
