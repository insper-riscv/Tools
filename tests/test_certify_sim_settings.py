"""certify: a suíte ACT4 recebe o `sim:` que o `sim` também aplica."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal

from riscv_tools import sim_runner
from riscv_tools.certify import core

pytestmark = pytest.mark.skipif(
    shutil.which("ghdl") is None, reason="needs ghdl on PATH"
)

_TOP = """entity top is
    generic (KEPT : string := "");
end entity top;
"""

_LIB = """package pkg is
end package pkg;
"""


def _run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **sim: Any
) -> dict[str, Any]:
    """Roda um ELF falso e devolve os argumentos passados a run_test."""
    sources = tmp_path / "vendor_dir"
    sources.mkdir()
    (sources / "top.vhd").write_text(_TOP, encoding="utf-8")
    (sources / "lib.vhd").write_text(_LIB, encoding="utf-8")
    monkeypatch.setenv("CERTIFY_SOURCES", str(sources))
    seen: dict[str, Any] = {}

    def run_test(**arguments: Any) -> bool:
        seen.update(arguments)
        return True

    def elfs(*_a: object, **_k: object) -> list[Path]:
        return [tmp_path / "a.elf"]

    def images(*_a: object) -> dict[str, Path]:
        return {
            "hex_path": tmp_path / "a.instr.hex",
            "boot_hex_path": tmp_path / "a.boot.hex",
        }

    monkeypatch.setattr(core, "suite_elfs", elfs)
    monkeypatch.setattr(core, "_write_elf_images", images)
    monkeypatch.setattr(sim_runner, "run_test", run_test)
    cfg: dict[str, Any] = {
        "act": {"target_config": "x"},
        "sim": {
            "toplevel": "top",
            "ghdl_std": "08",
            "vhdl_sources": ["$CERTIFY_SOURCES/top.vhd"],
            "parameters": {"KEPT": "{hex_path}", "ABSENT": "false"},
            **sim,
        },
    }
    core.run_suite(cfg, tmp_path, tmp_path / "build")
    return seen


def test_the_sim_section_reaches_the_certification_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Variáveis, flags, bibliotecas, run files e env são aplicados."""
    seen = _run(
        monkeypatch,
        tmp_path,
        ghdl_flags=["-fsynopsys"],
        libraries={"vendor_lib": ["$CERTIFY_SOURCES/lib.vhd"]},
        run_files={"init.hex": "{hex_path}"},
        env={"BOOT": "{boot_memory_hex_path}", "MIF": "{mif_path}"},
    )
    check_equal(
        seen["vhdl_sources"], [str(tmp_path / "vendor_dir" / "top.vhd")]
    )
    check_equal(seen["ghdl_flags"], ["-fsynopsys"])
    check(list(Path(seen["libraries_dir"]).glob("vendor_lib*.cf")))
    check_equal(seen["run_files"], {"init.hex": tmp_path / "a.instr.hex"})
    check_equal(
        seen["extra_env"], {"BOOT": str(tmp_path / "a.boot.hex"), "MIF": ""}
    )
    check_equal(seen["parameters"], {"KEPT": str(tmp_path / "a.instr.hex")})


def test_a_run_file_of_an_image_act4_does_not_write_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """O ACT4 não grava .mif, então um run file que o pede falha."""
    with pytest.raises(ValueError, match=r"init\.mif"):
        _run(monkeypatch, tmp_path, run_files={"init.mif": "{mif_path}"})
