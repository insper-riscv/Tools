"""Concurrency, path boundaries and checks of generated libraries."""

import json
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_in

from riscv_tools import libs_build
from riscv_tools.compiler import cxx
from riscv_tools.libs_build import debug
from riscv_tools.libs_build.key import library_march
from riscv_tools.libs_build.rust import RustKey, verify
from riscv_tools.libs_build.rust_target import RustTarget
from riscv_tools.multilib.toolchain import Toolchain


def test_the_gdbinit_is_written_under_a_lock_and_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Parallel generations of other keys cannot lose lines."""
    taken: list[str] = []
    real = libs_build.Cache.locked

    def record(cache: libs_build.Cache, name: str) -> Any:
        taken.append(name)
        return real(cache, name)

    monkeypatch.setattr(libs_build.Cache, "locked", record)
    debug.write_gdbinit(tmp_path, {"a": "1"})
    first = (tmp_path / "gdbinit").stat().st_ino
    path = debug.write_gdbinit(tmp_path, {"b": "2"})
    check_equal(taken, ["gdbinit", "gdbinit"])
    check(path.stat().st_ino != first)
    check_equal(
        path.read_text(),
        "set substitute-path a 1\nset substitute-path b 2\n",
    )
    check_equal(path.stat().st_mode & 0o777, 0o644)


def test_a_republish_never_shows_a_half_removed_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old folder leaves its name whole, then it is removed."""
    cache = libs_build.Cache(tmp_path)
    removed: list[Path] = []
    for text in ("old", "new"):
        scratch = cache.scratch()
        (scratch / "file").write_text(text)
        if text == "new":
            monkeypatch.setattr(
                "riscv_tools.libs_build.cache.shutil.rmtree", removed.append
            )
        cache.publish("key", scratch, lambda _: [])
    check_equal((tmp_path / "key" / "file").read_text(), "new")
    check(all(path != tmp_path / "key" for path in removed))


def test_a_folder_that_vanishes_during_the_check_is_not_cached(
    tmp_path: Path,
) -> None:
    """A lookup outside the lock answers None, without an error."""
    (tmp_path / "key").mkdir()

    def gone(folder: Path) -> list[str]:
        return [(folder / "missing").read_text()]

    check(libs_build.Cache(tmp_path).lookup("key", gone) is None)


def test_a_folder_that_only_ends_alike_is_not_the_variant(
    tmp_path: Path,
) -> None:
    """`my_rv32i/ilp32` is not the folder of `rv32i/ilp32`."""
    found = tmp_path / "my_rv32i" / "ilp32" / "libstdc++.a"
    found.parent.mkdir(parents=True)
    found.write_text("")
    check(not cxx.library_is_of_variant(str(found), "rv32i/ilp32"))
    check(cxx.library_is_of_variant(str(found), "my_rv32i/ilp32"))


@pytest.mark.parametrize(
    "line",
    [
        "a;@march=rv32i@mcmodel=medlow@mabi=ilp32",
        "a;@mabi=ilp32@march=rv32i",
    ],
)
def test_the_variants_are_read_in_any_order(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    """Other flags between or a swapped order keep the variant."""
    toolchain = Toolchain("riscv32-unknown-elf-gcc", "readelf")

    def ask(*_args: object) -> str:
        return f".;\n{line}\n"

    monkeypatch.setattr(Toolchain, "_ask", ask)
    found = toolchain.variants("rv32i", "ilp32")
    check_equal([abi for _, abi in found], ["ilp32"])


@pytest.mark.parametrize(
    ("march", "expected"),
    [
        ("rv32i_Zca_zcmop", "rv32i_Zca"),
        ("rv32i_zca2p0_zcmop", "rv32i_zca2p0"),
        ("rv32i_zcmop_Zca", "rv32i_zca"),
    ],
)
def test_one_extension_stays_once(march: str, expected: str) -> None:
    """The same extension in other case or version is not repeated."""
    check_equal(library_march(march), expected)


def _rust(tmp_path: Path, stamp: object) -> RustKey:
    """Write a folder of Rust libraries of RV64 with a given stamp."""
    target = RustTarget("riscv64i-x", "", '{"a": 1}')
    key = RustKey("1.0", target)
    (tmp_path / "rust.json").write_text(json.dumps(stamp))
    return key


def test_a_stamp_with_hashes_of_another_type_is_a_problem(
    tmp_path: Path,
) -> None:
    """`sha256` that is not an object is told, not an AttributeError."""
    key = _rust(tmp_path, {"sha256": ["x"]})
    check_in("sha256", " ".join(verify(tmp_path, key)))


def test_the_specification_of_the_target_is_checked(tmp_path: Path) -> None:
    """A missing or changed `<target>.json` rejects the folder."""
    key = _rust(tmp_path, {"sha256": {}})
    spec = tmp_path / "riscv64i-x.json"
    check_in("riscv64i-x.json", " ".join(verify(tmp_path, key)))
    spec.write_text('{"a": 2}')
    check_in("riscv64i-x.json", " ".join(verify(tmp_path, key)))
    spec.write_text(key.target.spec)
    check("riscv64i-x.json" not in " ".join(verify(tmp_path, key)))
