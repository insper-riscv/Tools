"""check-memory-map: `interrupts:` exige a extensão, como o generate."""

from pathlib import Path
from typing import Any

import pytest
from support import (
    ZICSR_INTERRUPTS_PLATFORM,
    check,
    check_equal,
    check_in,
    write_zicsr_platform,
)

from riscv_tools.memory_map import check_memory_map, checks

PLATFORM: dict[str, Any] = {
    **ZICSR_INTERRUPTS_PLATFORM,
    "peripherals": [
        {"name": "CLINT", "base": "0xE0000000", "size": "64K"},
    ],
    "interrupts": {"clock_hz": 50000000, "mtime_hz": 1000000},
}


def test_a_usual_address_width_still_needs_the_extension(
    tmp_path: Path,
) -> None:
    """`interrupts:` without `Interrupts` is a problem of the check."""
    path = write_zicsr_platform(tmp_path, PLATFORM, extras=[])
    _, problems = check_memory_map(path, tmp_path)
    check(problems)
    check_in("Interrupts", " ".join(str(p) for p in problems))


def test_a_profile_that_does_not_resolve_is_a_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The failure of `resolve` is reported, not raised."""

    def resolve(*_a: object) -> object:
        raise ValueError("no such profile")

    monkeypatch.setattr(checks, "resolve", resolve)
    path = write_zicsr_platform(tmp_path, PLATFORM)
    count, problems = check_memory_map(path, tmp_path)
    check_equal(count, 0)
    check_in("no such profile", str(problems[0]))
