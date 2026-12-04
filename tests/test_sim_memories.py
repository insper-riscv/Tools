"""Tests of the stack limit and of the FLASH storage of a simulation."""

import resource
from pathlib import Path

import pytest
from support import check_equal

from riscv_tools.sim_runner.memories import (
    MAX_FLASH_STORAGE_BYTES,
    check_flash_storage,
    raise_stack_limit,
)


def _map_package(tmp_path: Path, storage: int) -> list[str]:
    """Write the part of a map package that gives the storage."""
    path = tmp_path / "map_pkg.vhd"
    path.write_text(
        f"\tconstant FLASH_STORAGE_BYTES : positive := {storage};\n",
        encoding="utf-8",
    )
    return [str(tmp_path / "absent.vhd"), str(path)]


def test_the_stack_limit_goes_up_to_the_hard_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The soft limit of the stack becomes the hard limit."""
    asked: list[tuple[int, tuple[int, int]]] = []

    def limits(_kind: int) -> tuple[int, int]:
        return (8, 64)

    def keep(kind: int, pair: tuple[int, int]) -> None:
        asked.append((kind, pair))

    monkeypatch.setattr(resource, "getrlimit", limits)
    monkeypatch.setattr(resource, "setrlimit", keep)
    raise_stack_limit()
    check_equal(asked, [(resource.RLIMIT_STACK, (64, 64))])


def test_the_largest_storage_is_accepted(tmp_path: Path) -> None:
    """A storage at the limit is simulated."""
    check_flash_storage(_map_package(tmp_path, MAX_FLASH_STORAGE_BYTES))


def test_a_larger_storage_is_refused(tmp_path: Path) -> None:
    """A high base makes a storage that cannot be simulated."""
    sources = _map_package(tmp_path, 2 * MAX_FLASH_STORAGE_BYTES)
    with pytest.raises(SystemExit, match="FLASH storage of 16 MiB"):
        check_flash_storage(sources)
