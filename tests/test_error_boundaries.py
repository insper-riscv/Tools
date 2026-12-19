"""Failures at the edges of the package come out as their own errors."""

import sys
from pathlib import Path

import pytest
from support import check_equal, check_in

from riscv_tools.app_api import envelope, project_files
from riscv_tools.config_files import read_project_config
from riscv_tools.project.manifest import read_manifest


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
