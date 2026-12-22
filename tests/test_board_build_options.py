"""O `project.build` mantém as opções do pedido enquanto sonda."""

import argparse
import shutil
from pathlib import Path

import pytest
from multifpga_support import FIXTURES

from riscv_tools import memory_map
from riscv_tools.cli.board_generate_cmd import cmd_board_generate
from riscv_tools.memory_map import Mismatch


@pytest.fixture(autouse=True)
def _no_memory_map(monkeypatch: pytest.MonkeyPatch) -> None:
    """Faz as vezes dos arquivos do mapa de memória."""

    def write_all(
        _platform: Path, _root: Path, _overrides: object = None
    ) -> list[Path]:
        return []

    def check_all(
        _platform: Path, _root: Path, _overrides: object = None
    ) -> tuple[int, list[Mismatch]]:
        return 0, []

    monkeypatch.setattr(memory_map, "write_all", write_all)
    monkeypatch.setattr(memory_map, "check_all", check_all)


def _infer_the_clock(pins: Path) -> None:
    """Torna o pino do relógio de referência apenas inferido."""
    lines = pins.read_text(encoding="utf-8").splitlines()
    lines = [
        line.replace('confirmed: "repo"', 'confirmed: "inferred"')
        if '"CLOCK_50"' in line
        else line
        for line in lines
    ]
    pins.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build(
    root: Path, chips: str, accept: bool, inferred: bool = False
) -> Path:
    """Roda `board generate` para a fixture da DE0-CV."""
    shutil.copytree(FIXTURES / "boards", root / "boards")
    shutil.copytree(FIXTURES / "chips", root / chips)
    shutil.copytree(FIXTURES / "platforms", root / "platforms")
    if inferred:
        _infer_the_clock(root / "boards" / "de0-cv" / "pins.yaml")
    cmd_board_generate(
        argparse.Namespace(
            root=str(root),
            platform="platforms/de0-cv.yaml",
            select_board=None,
            out="build",
            boards_dir=None,
            chips_dir=None,
            target=[],
            seed=5,
            accept_inferred_pins=accept,
            check=False,
            no_boot_image=True,
            hand_qsf=None,
            hand_sdc=None,
            hand_pll=None,
            ignore_source=[],
        )
    )
    return root / "build" / "de0-cv-de0-cv" / "de0_cv_de0_cv.qsf"


def test_accepting_inferred_pins_reaches_the_first_pass(
    tmp_path: Path,
) -> None:
    """Com a opção, uma placa com pino inferido é gerada."""
    built = _build(tmp_path, "Memory/chips", accept=True, inferred=True)
    assert built.is_file()


def test_an_inferred_pin_without_the_option_is_refused(
    tmp_path: Path,
) -> None:
    """Sem a opção, a mesma placa continua recusada."""
    with pytest.raises(SystemExit):
        _build(tmp_path, "Memory/chips", accept=False, inferred=True)


def test_the_chips_come_from_the_catalog_of_the_root(tmp_path: Path) -> None:
    """Um repositório de memória tem `chips/` na raiz."""
    assert _build(tmp_path, "chips", accept=False).is_file()
