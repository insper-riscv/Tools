"""Valores que chegam à linha do Quartus continuam argumentos."""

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
    """Um caminho `.sof` não põe operação nem dispositivo no `-o`."""
    (tmp_path / sof).write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="E sof file"):
        program_only("cable", tmp_path, sof)


def test_the_project_name_is_not_an_option(tmp_path: Path) -> None:
    """Uma revisão que começa com `-` seria lida como flag."""
    with pytest.raises(ValueError, match="E project name"):
        compile_command("--help", CompileOptions())
    with pytest.raises(ValueError, match="E project name"):
        run_timing_paths(tmp_path, "-t")
