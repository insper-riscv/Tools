"""Tests that the version of the package is stated once, in the toml."""

import sys
import tomllib
from pathlib import Path

import pytest
from support import check_equal

import riscv_tools
from riscv_tools.cli.parser import main

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_package_version_matches_pyproject() -> None:
    """`riscv_tools.__version__` is the `version` of `pyproject.toml`.

    The release tag is `v` and this version, so the two numbers must not
    drift apart.
    """
    project = tomllib.loads(PYPROJECT.read_text())["project"]
    check_equal(riscv_tools.__version__, project["version"])


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_flag_prints_the_package_version(
    flag: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--version` prints the `pyproject.toml` version and exits 0."""
    monkeypatch.setattr(sys, "argv", ["riscv-tools", flag])
    with pytest.raises(SystemExit) as stop:
        main()
    project = tomllib.loads(PYPROJECT.read_text())["project"]
    check_equal(stop.value.code, 0)
    check_equal(capsys.readouterr().out.strip(), project["version"])
