"""Values that reach the Quartus command line stay arguments."""

from pathlib import Path

import pytest

from riscv_tools.quartus_program import (
    CompileOptions,
    compile_command,
    program_only,
)
from riscv_tools.timing_paths import run_timing_paths


@pytest.mark.parametrize("sof", ["a.sof;e;b.sof", "a.sof@2"])
def test_the_programmer_gets_one_operation(tmp_path: Path, sof: str) -> None:
    """A `.sof` path cannot add operations or devices to `-o`."""
    (tmp_path / sof).write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="E sof file"):
        program_only("cable", tmp_path, sof)


def test_the_project_name_is_not_an_option(tmp_path: Path) -> None:
    """A revision that starts with `-` would be read as a flag."""
    with pytest.raises(ValueError, match="E project name"):
        compile_command("--help", CompileOptions())
    with pytest.raises(ValueError, match="E project name"):
        run_timing_paths(tmp_path, "-t")
