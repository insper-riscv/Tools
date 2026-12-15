"""certify: the tests that run from the RAM variant of the target."""

from pathlib import Path
from typing import Any

import pytest
from support import check_equal

from riscv_tools import sim_runner
from riscv_tools.certify import core


def _target(vendor: Path, name: str, tests: list[str]) -> Path:
    """Write a test_config.yaml named `name` and a fake ELF per test."""
    config = vendor / f"{name}.yaml"
    config.write_text(f"name: {name}\n")
    elfs = vendor / "work" / name / "elfs"
    elfs.mkdir(parents=True)
    for test in tests:
        (elfs / f"{test}.elf").write_bytes(b"")
    return config


def _cfg(**act: Any) -> dict[str, Any]:
    """Build a config with the keys that suite_elfs reads."""
    base = {
        "vendor_dir": ".",
        "target_config": "flash.yaml",
        "extensions": "I,Zifencei",
        "jobs": 1,
    }
    return {"act": {**base, **act}}


def test_without_ram_tests_the_target_alone_runs(tmp_path: Path) -> None:
    """Without data_tests the run takes every ELF of the target."""
    _target(tmp_path, "flash", ["a", "fence"])
    elfs = core.suite_elfs(_cfg(), tmp_path, build=False)
    check_equal([e.stem for e in elfs], ["a", "fence"])


def test_a_ram_test_comes_from_the_variant(tmp_path: Path) -> None:
    """A test of data_tests is taken from the variant, once."""
    _target(tmp_path, "flash", ["a", "fence"])
    _target(tmp_path, "flash-ram", ["a", "fence"])
    cfg = _cfg(data_tests=["fence"], data_target_config="flash-ram.yaml")
    elfs = core.suite_elfs(cfg, tmp_path, build=False)
    check_equal([e.stem for e in elfs], ["a", "fence"])
    check_equal(elfs[0].parent.parent.name, "flash")
    check_equal(elfs[1].parent.parent.name, "flash-ram")


def test_a_missing_variant_elf_is_reported(tmp_path: Path) -> None:
    """A test of data_tests without an ELF in the variant raises."""
    _target(tmp_path, "flash", ["a", "fence"])
    _target(tmp_path, "flash-ram", ["a"])
    cfg = _cfg(data_tests=["fence"], data_target_config="flash-ram.yaml")
    with pytest.raises(FileNotFoundError):
        core.suite_elfs(cfg, tmp_path, build=False)


def test_the_suite_gives_the_toplevel_the_names_it_declares(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A config with the old names runs a top that has the new ones."""
    _target(tmp_path, "flash", ["a"])
    (tmp_path / "top.vhd").write_text(
        "entity top is\n    generic (\n"
        "        isa_m : boolean := false;\n"
        "        mem_l1i : boolean := false\n"
        "    );\nend entity top;\n"
    )
    passed: list[dict[str, Any]] = []

    def images(*_: object) -> dict[str, Path]:
        return {"hex_path": tmp_path / "a.hex"}

    def elfs(*_: object) -> list[Path]:
        return [tmp_path / "work" / "flash" / "elfs" / "a.elf"]

    def run(**arguments: Any) -> bool:
        passed.append(arguments["parameters"])
        return True

    monkeypatch.setattr(core, "suite_elfs", elfs)
    monkeypatch.setattr(core, "_write_elf_images", images)
    monkeypatch.setattr(sim_runner, "run_test", run)
    cfg = _cfg(sim_parameters={"isa_m": "true"})
    cfg["sim"] = {
        "toplevel": "top",
        "ghdl_std": "08",
        "vhdl_sources": ["top.vhd"],
        "parameters": {"ISA_M": "false", "MEM_L1I": "true"},
    }
    core.run_suite(cfg, tmp_path, tmp_path / "build")
    check_equal(passed, [{"MEM_L1I": "true", "isa_m": "true"}])
