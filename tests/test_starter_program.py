"""Tests for the first program of a new project."""

from pathlib import Path

import pytest
from new_project_support import workspace_of
from support import check, check_equal, check_false, check_in

from riscv_tools.board_generate.core import Generated, GenerateRequest
from riscv_tools.cli.discovery import discover_tests
from riscv_tools.new_project import ProjectSpec
from riscv_tools.new_project import build as build_module
from riscv_tools.new_project.create import Request, create_project
from riscv_tools.new_project.starter import STARTER_PROGRAM, write_starter

_CONFIG = {"paths": {"c_dir": "tests/c", "asm_dir": "tests/asm"}}
_TOP = "entity top is end entity;\n"


@pytest.fixture(autouse=True)
def fake_top(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the rendering of the board project by an empty top."""

    def render(request: GenerateRequest) -> Generated:
        check(request.platform_file.is_file())
        return Generated("n", "f", {"top.vhd": _TOP}, [], None)

    monkeypatch.setattr(build_module, "generate", render)


def _create(tmp_path: Path, *, software: bool) -> Path:
    """Create a project in a small workspace and give the workspace."""
    workspace = workspace_of(tmp_path / "hardware")
    spec = ProjectSpec(
        name="demo", board="de0-cv", profile="rv32im", software=software
    )
    create_project(
        Request(
            spec,
            tmp_path,
            lambda _folder: None,
            workspace=workspace,
            generate=False,
        )
    )
    return workspace


def test_a_project_with_programs_starts_with_one(tmp_path: Path) -> None:
    """`compile` finds the starter program, which uses `stdio`."""
    workspace = _create(tmp_path, software=True)
    program = workspace / STARTER_PROGRAM
    check_equal(discover_tests(workspace, _CONFIG), [program])
    check_in("#include <stdio.h>", program.read_text(encoding="utf-8"))


def test_a_project_without_programs_gets_none(tmp_path: Path) -> None:
    """Without `software` no test folder is made."""
    workspace = _create(tmp_path, software=False)
    check_false((workspace / "tests").exists())


@pytest.mark.parametrize("taken", [STARTER_PROGRAM, "tests/asm/ola/src.S"])
def test_an_existing_program_is_kept(tmp_path: Path, taken: str) -> None:
    """A program with the same name is left as it is, and alone."""
    own = tmp_path / taken
    own.parent.mkdir(parents=True)
    own.write_text("mine\n", encoding="utf-8")
    check(write_starter(tmp_path) is None)
    check_equal(own.read_text(encoding="utf-8"), "mine\n")
    check_equal(discover_tests(tmp_path, _CONFIG), [own])


def test_other_programs_stay_beside_the_starter(tmp_path: Path) -> None:
    """A workspace with other programs also gets the starter."""
    other = tmp_path / "tests/c/outro/src.c"
    other.parent.mkdir(parents=True)
    other.write_text("mine\n", encoding="utf-8")
    check(write_starter(tmp_path) == tmp_path / STARTER_PROGRAM)
    check_equal(other.read_text(encoding="utf-8"), "mine\n")
