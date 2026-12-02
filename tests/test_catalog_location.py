"""Testes de onde o catálogo de placas é achado."""

from pathlib import Path

from support import check_equal

from riscv_tools.board.runtime import boards_directories
from riscv_tools.board_schema import Catalog
from riscv_tools.catalog_location import boards_folder, find_boards_folder


def _make(root: Path, *parts: str) -> Path:
    """Cria uma pasta de catálogo com a subpasta das famílias."""
    folder = root.joinpath(*parts)
    (folder / "families").mkdir(parents=True)
    return folder


def test_boards_folder_of_a_platform_repository(tmp_path: Path) -> None:
    """Sem a pasta `Platform`, o catálogo é `boards/`."""
    check_equal(boards_folder(tmp_path), tmp_path / "boards")
    check_equal(Catalog.for_root(tmp_path).boards, tmp_path / "boards")


def test_mounted_platform_wins(tmp_path: Path) -> None:
    """`Platform/boards` vence `boards/`."""
    _make(tmp_path, "boards")
    mounted = _make(tmp_path, "Platform", "boards")
    check_equal(boards_folder(tmp_path), mounted)
    check_equal(Catalog.for_root(tmp_path).boards, mounted)


def test_empty_platform_folder_is_ignored(tmp_path: Path) -> None:
    """Um submódulo `Platform` não iniciado não esconde `boards/`."""
    (tmp_path / "Platform").mkdir()
    old = _make(tmp_path, "boards")
    check_equal(boards_folder(tmp_path), old)


def test_find_from_a_platform_file(tmp_path: Path) -> None:
    """Subindo do arquivo, o primeiro catálogo com famílias vale."""
    platform = tmp_path / "src" / "fam" / "name" / "platform.yaml"
    platform.parent.mkdir(parents=True)
    check_equal(find_boards_folder(platform), None)
    old = _make(tmp_path, "boards")
    check_equal(find_boards_folder(platform), old)
    mounted = _make(tmp_path, "Platform", "boards")
    check_equal(find_boards_folder(platform), mounted)


def test_board_identification_reads_the_mounted_catalog(
    tmp_path: Path,
) -> None:
    """A identificação de placas lê o catálogo montado."""
    mounted = _make(tmp_path, "Platform", "boards")
    check_equal(boards_directories([], tmp_path)[0], mounted)
