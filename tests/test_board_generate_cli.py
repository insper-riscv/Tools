"""Testes do subcomando `board generate`."""

import argparse
import shutil
from pathlib import Path

import pytest
from multifpga_support import FIXTURES

from riscv_tools import memory_map
from riscv_tools.board_generate import project
from riscv_tools.cli.board_generate_cmd import cmd_board_generate
from riscv_tools.memory_map import Mismatch


@pytest.fixture(name="written", autouse=True)
def _written_fixture(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Substitui os arquivos do mapa de memória."""
    platforms: list[Path] = []

    def write_all(
        platform: Path, root: Path, _overrides: object = None
    ) -> list[Path]:
        platforms.append(platform)
        return [root / "m.vhd"]

    monkeypatch.setattr(memory_map, "write_all", write_all)

    def check_all(
        _platform: Path, _root: Path, _overrides: object = None
    ) -> tuple[int, list[Mismatch]]:
        return 1, []

    monkeypatch.setattr(memory_map, "check_all", check_all)
    return platforms


def _root(tmp_path: Path) -> Path:
    """Copia as fixtures para onde o comando as procura."""
    shutil.copytree(FIXTURES / "boards", tmp_path / "boards")
    shutil.copytree(FIXTURES / "chips", tmp_path / "Memory" / "chips")
    shutil.copytree(FIXTURES / "platforms", tmp_path / "platforms")
    shutil.copytree(FIXTURES / "handwritten", tmp_path / "hand")
    return tmp_path


def _args(root: Path, **changes: object) -> argparse.Namespace:
    """Argumentos do `board generate`."""
    base: dict[str, object] = {
        "root": str(root),
        "platform": "platforms/de0-cv.yaml",
        "select_board": None,
        "out": "build",
        "boards_dir": None,
        "chips_dir": None,
        "target": [],
        "seed": 5,
        "accept_inferred_pins": False,
        "check": False,
        "no_boot_image": True,
        "hand_qsf": None,
        "hand_sdc": None,
        "hand_pll": None,
        "ignore_source": [],
    }
    return argparse.Namespace(**(base | changes))


def test_the_command_writes_the_project_under_the_build_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A saída é `build/<platform>-<board>/`."""
    root = _root(tmp_path)
    cmd_board_generate(_args(root))
    assert (root / "build" / "de0-cv-de0-cv" / "de0_cv_de0_cv.qsf").is_file()
    assert "project written to" in capsys.readouterr().out


def test_the_memory_images_of_the_platform_enter_the_project(
    tmp_path: Path,
) -> None:
    """O `.mif` ao lado do arquivo da plataforma entra no projeto."""
    root = _root(tmp_path)
    for name in ("init.mif", "boot_memory_init.mif"):
        (root / "platforms" / name).write_text(f"-- {name}\n")
    cmd_board_generate(_args(root))
    folder = root / "build" / "de0-cv-de0-cv"
    for name in ("init.mif", "boot_memory_init.mif"):
        assert (folder / name).read_text() == f"-- {name}\n"


def test_a_platform_without_images_gets_no_mif_in_the_project(
    tmp_path: Path,
) -> None:
    """Nada é gravado para uma imagem que a plataforma não tem."""
    root = _root(tmp_path)
    cmd_board_generate(_args(root))
    folder = root / "build" / "de0-cv-de0-cv"
    assert not (folder / "init.mif").exists()
    assert not (folder / "boot_memory_init.mif").exists()


def test_the_check_flags_a_missing_or_stale_memory_image(
    tmp_path: Path,
) -> None:
    """`--check` acusa projeto cuja imagem difere do arquivo."""
    root = _root(tmp_path)
    (root / "platforms" / "boot_memory_init.mif").write_text("new\n")
    cmd_board_generate(_args(root))
    folder = root / "build" / "de0-cv-de0-cv"
    (folder / "boot_memory_init.mif").write_text("old\n")
    with pytest.raises(SystemExit):
        cmd_board_generate(_args(root, check=True))
    (folder / "boot_memory_init.mif").write_text("new\n")
    cmd_board_generate(_args(root, check=True))


def test_the_report_flags_exit_zero_when_nothing_is_lost(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Frente aos arquivos reais, só os nomes gerados diferem."""
    root = _root(tmp_path)
    sources = ["--ignore-source"]
    del sources
    ignored = [
        line.rsplit("/", 1)[-1].split()[-1]
        for line in (root / "hand" / "de0-cv.qsf").read_text().splitlines()
        if line.startswith(
            (
                "set_global_assignment -name VHDL_FILE",
                "set_global_assignment -name QIP_FILE",
                "set_global_assignment -name VERILOG_FILE",
            )
        )
    ]
    cmd_board_generate(
        _args(
            root,
            hand_qsf=str(root / "hand" / "de0-cv.qsf"),
            hand_sdc=str(root / "hand" / "de0-cv.sdc"),
            hand_pll=str(root / "hand" / "sdram_platform_pll.v"),
            ignore_source=ignored,
        )
    )
    out = capsys.readouterr().out
    assert "[pins] equivalent" in out
    assert "[pll] equivalent" in out
    assert "[sources] equivalent" in out


@pytest.mark.parametrize("given", ["hand_qsf", "hand_sdc", "hand_pll"])
def test_the_report_flags_go_together(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], given: str
) -> None:
    """Uma opção sozinha é erro de entrada, e nada é gravado."""
    root = _root(tmp_path)
    with pytest.raises(SystemExit) as caught:
        cmd_board_generate(_args(root, **{given: "hand/de0-cv.qsf"}))
    assert caught.value.code == 2
    assert "go together" in capsys.readouterr().err
    assert not (root / "build").exists()


def test_an_invalid_input_exits_with_status_two(tmp_path: Path) -> None:
    """Uma placa desconhecida é erro de entrada, status 2."""
    root = _root(tmp_path)
    with pytest.raises(SystemExit) as caught:
        cmd_board_generate(_args(root, select_board="de2-116"))
    assert caught.value.code == 2


def test_check_passes_after_a_write_and_fails_on_a_changed_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--check` não grava nada e acha um arquivo diferente."""
    root = _root(tmp_path)
    cmd_board_generate(_args(root))
    qsf = root / "build" / "de0-cv-de0-cv" / "de0_cv_de0_cv.qsf"
    cmd_board_generate(_args(root, check=True))
    qsf.write_text(qsf.read_text() + "# edited by hand\n")
    with pytest.raises(SystemExit) as caught:
        cmd_board_generate(_args(root, check=True))
    assert caught.value.code == 1
    assert "out of date" in capsys.readouterr().err
    assert "# edited by hand" in qsf.read_text()


def test_check_reports_a_project_that_was_never_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Projeto ausente é problema para o `--check`, que não o grava."""
    root = _root(tmp_path)
    with pytest.raises(SystemExit) as caught:
        cmd_board_generate(_args(root, check=True))
    assert caught.value.code == 1
    assert "missing" in capsys.readouterr().err
    assert not (root / "build").exists()


def test_the_memory_map_goes_through_generate_memory_map(
    tmp_path: Path,
    written: list[Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Plataforma com `generate` tem o mapa feito pelo mesmo código."""
    root = _root(tmp_path)
    cmd_board_generate(_args(root))
    assert [path.name for path in written] == ["de0-cv.yaml"]
    assert "generated: m.vhd" in capsys.readouterr().out
    cmd_board_generate(_args(root, check=True))
    assert len(written) == 1


def test_the_top_field_of_the_platform_is_the_default_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem `--target`, o fecho é o do campo `top`."""
    root = _root(tmp_path)
    seen: list[list[str]] = []

    def sources(
        _root: Path, targets: list[str], _project: Path
    ) -> tuple[str, ...]:
        seen.append(targets)
        return ()

    def load_platform(
        _path: Path, _overrides: object = None
    ) -> dict[str, object]:
        return {"generate": {}, "top": "my_top"}

    monkeypatch.setattr(project, "sources_of", sources)
    monkeypatch.setattr(memory_map, "load_platform", load_platform)
    cmd_board_generate(_args(root))
    cmd_board_generate(_args(root, target=["other"]))
    assert seen == [["my_top"], ["other"]]


def test_sources_start_from_the_checkout_that_holds_the_platform(
    tmp_path: Path,
) -> None:
    """Uma raiz consumidora usa o repositório do submódulo."""
    repo = tmp_path / "Insper-RISC-V"
    platform = repo / "src/fam/p/platform.yaml"
    platform.parent.mkdir(parents=True)
    platform.write_text("platform: p\n")
    (repo / "paths.yaml").write_text("tree: {}\n")
    assert project.repository_root(platform, tmp_path) == repo


def test_a_platform_in_the_workspace_keeps_the_workspace_root(
    tmp_path: Path,
) -> None:
    """Quando o workspace é o repositório, nada muda."""
    platform = tmp_path / "src/fam/p/platform.yaml"
    platform.parent.mkdir(parents=True)
    platform.write_text("platform: p\n")
    (tmp_path / "paths.yaml").write_text("tree: {}\n")
    assert project.repository_root(platform, tmp_path) == tmp_path


def test_without_a_manifest_the_workspace_root_is_the_fallback(
    tmp_path: Path,
) -> None:
    """Sem `paths.yaml` acima da plataforma, vale a raiz."""
    platform = tmp_path / "p/platform.yaml"
    platform.parent.mkdir()
    platform.write_text("platform: p\n")
    fallback = tmp_path / "workspace"
    assert project.repository_root(platform, fallback) == fallback


def test_a_consumer_root_writes_the_map_files_in_the_platform_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Os arquivos do mapa são do repositório da plataforma."""
    repo = _root(tmp_path / "consumer" / "Insper-RISC-V")
    (repo / "paths.yaml").write_text("tree: {}\n")
    roots: list[Path] = []

    def write_all(
        _platform: Path, root: Path, _overrides: object = None
    ) -> list[Path]:
        roots.append(root)
        return []

    monkeypatch.setattr(memory_map, "write_all", write_all)
    consumer = tmp_path / "consumer"
    cmd_board_generate(
        _args(
            consumer,
            platform="Insper-RISC-V/platforms/de0-cv.yaml",
            boards_dir="Insper-RISC-V/boards",
            chips_dir="Insper-RISC-V/Memory/chips",
        )
    )
    assert roots == [repo]


def test_a_platform_without_the_boot_image_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sem o `boot_memory_init.mif`, o comando para com status 2."""
    root = _root(tmp_path)
    with pytest.raises(SystemExit) as stop:
        cmd_board_generate(_args(root, no_boot_image=False))
    assert stop.value.code == 2
    assert "boot_memory_init.mif is missing" in capsys.readouterr().err
    assert not (root / "build").exists()


def test_the_boot_image_next_to_the_platform_lets_it_go_on(
    tmp_path: Path,
) -> None:
    """Com o arquivo ao lado da plataforma, o projeto é gravado."""
    root = _root(tmp_path)
    (root / "platforms" / project.BOOT_IMAGE).write_text(
        "DEPTH = 1;\n", encoding="utf-8"
    )
    cmd_board_generate(_args(root, no_boot_image=False))
    assert any((root / "build").glob("*/*.qpf"))


def test_no_boot_image_goes_on_without_the_file(tmp_path: Path) -> None:
    """A opção é o jeito explícito de dispensar a imagem."""
    root = _root(tmp_path)
    cmd_board_generate(_args(root, no_boot_image=True))
    assert any((root / "build").glob("*/*.qpf"))
