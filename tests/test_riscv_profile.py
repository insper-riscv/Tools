"""Testes da conferência do perfil RISC-V de uma plataforma."""

import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from support import check_equal, check_in, check_not_in

from riscv_tools.extensions import TABLE, load_table
from riscv_tools.extensions.table import TABLE_FILE
from riscv_tools.extensions.vhdl import profile_asserts, switch_of
from riscv_tools.memory_map.config_pkg import render_variant
from riscv_tools.memory_map.core import load_platform

REAL = Path(__file__).resolve().parent / "fixtures" / "real_platform"
PLATFORM = "src/cyclone-v/de0-cv/platform.yaml"


def _render(
    root: Path,
    core: dict[str, Any],
    overrides: dict[str, bool | int] | None = None,
) -> str:
    """O `config_pkg` da DE0-CV com as chaves de `core` trocadas."""
    shutil.copytree(REAL, root, dirs_exist_ok=True)
    path = root / PLATFORM
    data = yaml.safe_load(path.read_text("utf-8"))
    data["core"].update(core)
    path.write_text(yaml.safe_dump(data, sort_keys=False), "utf-8")
    return render_variant(load_platform(path), path, root, overrides)


def test_rvi20u32_is_accepted_on_the_platform_of_today(
    tmp_path: Path,
) -> None:
    """A DE0-CV atende o RVI20U32 e o pacote o declara e confere."""
    text = _render(tmp_path, {"riscv_profile": "rvi20u32"})
    check_in('constant ISA_PROFILE : string := "RVI20U32";', text)
    check_in('report "RVI20U32 exige a base I"', text)
    check_in('report "RVI20U32 exige XLEN 32"', text)


def test_without_a_profile_the_package_does_not_change(
    tmp_path: Path,
) -> None:
    """Sem a chave o pacote não ganha nada."""
    check_not_in("ISA_PROFILE", _render(tmp_path, {}))


@pytest.mark.parametrize(
    ("core", "overrides", "message"),
    [
        ({"base": "E"}, None, "RVI20U32 needs base I"),
        ({}, {"IS_E": True}, "RVI20U32 needs base I"),
        ({}, {"IS_64": True}, "RVI20U32 needs XLEN 32"),
    ],
)
def test_a_missing_item_is_refused_by_name(
    tmp_path: Path,
    core: dict[str, Any],
    overrides: dict[str, bool | int] | None,
    message: str,
) -> None:
    """A recusa diz o que falta."""
    with pytest.raises(ValueError, match=message):
        _render(tmp_path, {**core, "riscv_profile": "RVI20U32"}, overrides)


def test_an_unknown_profile_is_refused(tmp_path: Path) -> None:
    """Um nome fora da tabela é recusado com os conhecidos."""
    with pytest.raises(ValueError, match="known: RVI20U32"):
        _render(tmp_path, {"riscv_profile": "RVA23U64"})


def test_a_required_extension_is_named(tmp_path: Path) -> None:
    """Um perfil com extensões diz qual falta, no Tools e no VHDL."""
    raw = yaml.safe_load(TABLE_FILE.read_text("utf-8"))
    raw["riscv_profiles"].append(
        {"name": "TEST", "xlen": 32, "base": "I", "requires": ["Zicsr", "M"]}
    )
    path = tmp_path / "table.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), "utf-8")
    table = load_table(path)
    with pytest.raises(ValueError, match="TEST needs M"):
        table.check_riscv_profile("test", 32, "I", {"Zicsr"})
    check_equal(
        table.check_riscv_profile("test", 32, "I", {"Zicsr", "M"}), "TEST"
    )
    text = profile_asserts(table, switch_of, "IS_64", "IS_E")
    check_in('assert ISA_PROFILE /= "TEST" or HAS_M', text)
    check_in('report "TEST exige M"', text)
    check_equal(TABLE.riscv_profile("RVI20U32").requires, ())
