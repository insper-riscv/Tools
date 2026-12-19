"""Failures at the edges of the package come out as their own errors."""

import sys
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_false, check_in

from riscv_tools import cli, flash_load
from riscv_tools.app_api import base, envelope, project_files
from riscv_tools.config_files import read_project_config
from riscv_tools.jtag import hardware
from riscv_tools.process import ToolRefusedError, ToolTimeoutError
from riscv_tools.project import doctor
from riscv_tools.project.manifest import read_manifest

FAILURES = [ToolRefusedError("x was not found"), ToolTimeoutError("x ran")]


def _raiser(error: Exception) -> Any:
    """Stand for a runner that fails with `error`."""

    def run(*_args: object, **_kwargs: object) -> Any:
        """Fail."""
        raise error

    return run


@pytest.mark.parametrize("error", FAILURES)
def test_a_jtagconfig_that_cannot_run_is_an_unhealthy_chain(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """The poll gets False, not an exception."""
    monkeypatch.setattr(hardware, "run_tool", _raiser(error))
    check_false(hardware.jtag_chain_healthy())


def test_the_doctor_says_that_jtagconfig_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`project doctor` has no traceback without Quartus."""
    monkeypatch.setattr(doctor, "run_tool", _raiser(FAILURES[0]))
    check_in("jtagconfig did not run", doctor.probe_jtag())


@pytest.mark.parametrize("error", FAILURES)
def test_a_git_query_that_cannot_run_gives_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: Exception
) -> None:
    """The base answers that it does not know."""
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(base, "run_tool", _raiser(error))
    check(base.commit_of(tmp_path) is None)


@pytest.mark.parametrize("text", ["a: [1\n", "- a\n- b\n"])
def test_a_broken_configuration_is_a_value_error(
    tmp_path: Path, text: str
) -> None:
    """Malformed YAML and a list name the file."""
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match=r"config\.yaml"):
        read_project_config(path, ())
    with pytest.raises(ValueError, match=r"config\.yaml"):
        read_manifest(path)


@pytest.mark.parametrize("text", ["", "- a\n", "provides:\n  x_board: 1\n"])
def test_a_paths_file_without_the_shape_is_a_value_error(text: str) -> None:
    """An empty or odd `paths.yaml` is told, not an AttributeError."""
    with pytest.raises(ValueError, match=r"paths\.yaml"):
        project_files.listed_requires(text, "x_board")


def test_a_broken_yaml_stays_inside_the_envelope(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The app still receives its JSON document."""

    def action() -> envelope.Reply:
        project_files.listed_requires("a: [1\n", "x_board")
        return envelope.Reply({})

    with pytest.raises(SystemExit) as stop:
        envelope.run("platform.show", action)
    check_equal(stop.value.code, 1)
    check_in('"code": "invalid_request"', capsys.readouterr().out)


def test_the_command_line_reports_a_failure_in_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A broken configuration ends with a message and status 1."""
    path = tmp_path / "config.yaml"
    path.write_text("a: [1\n")
    words = [f"--config={path}", f"--root={tmp_path}", "compile", "--emit=hex"]
    monkeypatch.setattr(sys, "argv", ["riscv-tools", *words])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_in("riscv-tools compile:", str(stop.value.code))
    check_in("config.yaml", str(stop.value.code))


def _segment(address: int, size: int) -> flash_load.ElfSegment:
    """Give a segment of zeros."""
    return flash_load.ElfSegment(address, bytes(size))


def test_overlapping_segments_are_an_elf_error() -> None:
    """Two segments on the same bytes are refused."""
    with pytest.raises(flash_load.ElfError, match="overlap"):
        flash_load.flat_binary([_segment(0, 8), _segment(4, 8)])


def test_segments_far_apart_are_refused_before_the_padding() -> None:
    """No gigabytes of zeros are made for a bank that is small."""
    far = [_segment(0, 4), _segment(1 << 28, 4)]
    with pytest.raises(flash_load.ElfError, match="limit"):
        flash_load.flat_binary(far)
    with pytest.raises(flash_load.ElfError, match="limit"):
        flash_load.flat_binary([_segment(0, 4), _segment(16, 4)], 8)
    check_equal(
        flash_load.flat_binary([_segment(4, 2), _segment(8, 2)], 6),
        (4, bytes(6)),
    )
