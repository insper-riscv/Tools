"""Falhas nas bordas do pacote saem como erros do próprio pacote."""

import sys
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_false, check_in

from riscv_tools import cli, flash_load
from riscv_tools.app_api import base, edit, envelope, project_files
from riscv_tools.config_files import read_project_config
from riscv_tools.jtag import hardware
from riscv_tools.process import ToolRefusedError, ToolTimeoutError
from riscv_tools.project import doctor
from riscv_tools.project.manifest import read_manifest

FAILURES = [ToolRefusedError("x was not found"), ToolTimeoutError("x ran")]


def _raiser(error: Exception) -> Any:
    """Representa um executor que falha com `error`."""

    def run(*_args: object, **_kwargs: object) -> Any:
        """Falha."""
        raise error

    return run


@pytest.mark.parametrize("error", FAILURES)
def test_a_jtagconfig_that_cannot_run_is_an_unhealthy_chain(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """A consulta periódica recebe False, não uma exceção."""
    monkeypatch.setattr(hardware, "run_tool", _raiser(error))
    check_false(hardware.jtag_chain_healthy())


def test_the_doctor_says_that_jtagconfig_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`project doctor` não mostra traceback sem o Quartus."""
    monkeypatch.setattr(doctor, "run_tool", _raiser(FAILURES[0]))
    check_in("jtagconfig did not run", doctor.probe_jtag())


@pytest.mark.parametrize("error", FAILURES)
def test_a_git_query_that_cannot_run_gives_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: Exception
) -> None:
    """A base responde que não sabe."""
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(base, "run_tool", _raiser(error))
    check(base.commit_of(tmp_path) is None)


@pytest.mark.parametrize("text", ["a: [1\n", "- a\n- b\n"])
def test_a_broken_configuration_is_a_value_error(
    tmp_path: Path, text: str
) -> None:
    """YAML malformado e uma lista geram erros que citam o arquivo."""
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match=r"config\.yaml"):
        read_project_config(path, ())
    with pytest.raises(ValueError, match=r"config\.yaml"):
        read_manifest(path)


@pytest.mark.parametrize("text", ["", "- a\n", "provides:\n  x_board: 1\n"])
def test_a_paths_file_without_the_shape_is_a_value_error(text: str) -> None:
    """`paths.yaml` vazio ou estranho é avisado sem AttributeError."""
    with pytest.raises(ValueError, match=r"paths\.yaml"):
        project_files.listed_requires(text, "x_board")


@pytest.mark.parametrize("requires", ["1", "abc", "{a: 1}"])
def test_requires_that_is_not_a_list_is_a_value_error(requires: str) -> None:
    """Um número, um texto ou um mapeamento é avisado, não iterado."""
    text = f"provides:\n  x_board:\n    requires: {requires}\n"
    with pytest.raises(ValueError, match=r"x_board\.requires is not a list"):
        project_files.listed_requires(text, "x_board")


def test_an_empty_requires_is_an_empty_list() -> None:
    """Uma chave sem valor não lista nada."""
    text = "provides:\n  x_board:\n    requires:\n"
    check_equal(project_files.listed_requires(text, "x_board"), [])


def test_a_broken_yaml_stays_inside_the_envelope(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """O app ainda recebe o seu documento JSON."""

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
    """Uma configuração quebrada termina com mensagem e status 1."""
    path = tmp_path / "config.yaml"
    path.write_text("a: [1\n")
    words = [f"--config={path}", f"--root={tmp_path}", "compile", "--emit=hex"]
    monkeypatch.setattr(sys, "argv", ["riscv-tools", *words])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_in("riscv-tools compile:", str(stop.value.code))
    check_in("config.yaml", str(stop.value.code))


def _segment(address: int, size: int) -> flash_load.ElfSegment:
    """Fornece um segmento de zeros."""
    return flash_load.ElfSegment(address, bytes(size))


def test_overlapping_segments_are_an_elf_error() -> None:
    """Dois segmentos sobre os mesmos bytes são recusados."""
    with pytest.raises(flash_load.ElfError, match="overlap"):
        flash_load.flat_binary([_segment(0, 8), _segment(4, 8)])


def test_segments_far_apart_are_refused_before_the_padding() -> None:
    """Não se geram gigabytes de zeros para um banco que é pequeno."""
    far = [_segment(0, 4), _segment(1 << 28, 4)]
    with pytest.raises(flash_load.ElfError, match="limit"):
        flash_load.flat_binary(far)
    with pytest.raises(flash_load.ElfError, match="limit"):
        flash_load.flat_binary([_segment(0, 4), _segment(16, 4)], 8)
    check_equal(
        flash_load.flat_binary([_segment(4, 2), _segment(8, 2)], 6),
        (4, bytes(6)),
    )


def test_a_write_that_fails_keeps_every_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Os arquivos mudam juntos ou nenhum muda, e mantêm seu modo."""
    first, second = tmp_path / "a", tmp_path / "sub" / "b"
    second.parent.mkdir()
    first.write_text("old a")
    second.write_text("old b")
    first.chmod(0o755)
    real = Path.write_text

    def fail_on_b(path: Path, *args: Any, **kwargs: Any) -> int:
        if path.name.startswith(("b", ".b")):
            raise OSError("disk full")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_on_b)
    with pytest.raises(OSError, match="disk full"):
        edit.write_files({first: "new a", second: "new b"})
    check_equal(first.read_text(), "old a")
    check_equal(sorted(p.name for p in tmp_path.rglob("*")), ["a", "b", "sub"])
    monkeypatch.undo()
    edit.write_files({first: "new a", second: "new b"})
    check_equal((first.read_text(), second.read_text()), ("new a", "new b"))
    check_equal(first.stat().st_mode & 0o777, 0o755)


def _same(folder: Path) -> Path:
    """Faz o papel da verificação da cópia."""
    return folder


def _unknown(*_args: object) -> None:
    """Representa uma consulta ao `git` sem resposta."""


def test_a_failed_update_restores_the_old_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cópia que existia continua lá após uma troca que falha."""
    copy = tmp_path / "base"
    copy.mkdir()
    (copy / "mark").write_text("old")
    monkeypatch.setattr(base, "require", _same)
    monkeypatch.setattr(base, "_git", _unknown)

    def fetch(folder: Path, _source: str) -> None:
        folder.mkdir()

    monkeypatch.setattr(base, "fetch", fetch)
    real = Path.rename

    def fail_new(path: Path, target: Path) -> Path:
        if path.name == "base.new":
            raise OSError("cannot rename")
        return real(path, target)

    monkeypatch.setattr(Path, "rename", fail_new)
    with pytest.raises(OSError, match="cannot rename"):
        base.update(copy)
    check_equal((copy / "mark").read_text(), "old")
