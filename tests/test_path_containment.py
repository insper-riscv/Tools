"""Caminhos de uma configuração ou repositório ficam na pasta deles."""

from pathlib import Path

import pytest
from new_project_support import write
from support import check

from riscv_tools.quartus_program import (
    MifInit,
    QuartusProject,
    full_reconfigure,
    program_only,
)
from riscv_tools.quartus_program import core as program_core


@pytest.fixture(name="project")
def _project_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Dá uma pasta de projeto ao lado de uma que tem de sobreviver."""

    def nothing(_command: list[str]) -> None:
        """Faz as vezes da execução do Quartus."""

    monkeypatch.setattr(program_core, "_run_captured", nothing)
    write(tmp_path / "victim/keep", "keep")
    (tmp_path / "project").mkdir()
    return tmp_path / "project"


@pytest.mark.parametrize("stale", ["../victim", "/", ".", "link"])
def test_only_folders_inside_the_project_are_deleted(
    tmp_path: Path, project: Path, stale: str
) -> None:
    """`stale_cache_dirs` não apaga nada fora do projeto."""
    (project / "link").symlink_to(tmp_path / "victim")
    write(project / "keep", "keep")
    if stale == "/":
        stale = str(tmp_path / "victim")
    with pytest.raises(ValueError, match="not a path inside"):
        full_reconfigure(
            QuartusProject("c", project, "p", "p.sof", [stale]), None
        )
    check((tmp_path / "victim/keep").is_file())
    check((project / "keep").is_file())


def test_the_mif_is_copied_only_inside_the_project(
    tmp_path: Path, project: Path
) -> None:
    """Um `*_mif_target` não sobrescreve arquivo em outro lugar."""
    write(tmp_path / "new.mif", "new")
    with pytest.raises(ValueError, match="not a path inside"):
        full_reconfigure(
            QuartusProject("c", project, "p", "p.sof", []),
            MifInit("../victim/keep", tmp_path / "new.mif"),
        )
    check((tmp_path / "victim/keep").read_text(encoding="utf-8") == "keep")


@pytest.mark.parametrize("sof", ["../victim/p.sof", "link/p.sof"])
def test_the_sof_stays_inside_the_project(
    tmp_path: Path, project: Path, sof: str
) -> None:
    """Um `quartus.sof_file` não aponta um bitstream em outro lugar."""
    (project / "link").symlink_to(tmp_path / "victim")
    write(tmp_path / "victim/p.sof", "sof")
    with pytest.raises(ValueError, match="not a path inside"):
        program_only("c", project, sof)
    with pytest.raises(ValueError, match="not a path inside"):
        full_reconfigure(QuartusProject("c", project, "p", sof, []), None)
