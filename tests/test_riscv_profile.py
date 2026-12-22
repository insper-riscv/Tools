"""Testes da conferência do perfil RISC-V de uma plataforma."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import (
    check_equal,
    check_in,
    check_not_in,
    write_de0cv,
    write_full_matrix,
)

from riscv_tools.config_package.config_pkg import render_variant
from riscv_tools.extensions import TABLE, load_table
from riscv_tools.extensions.table import TABLE_FILE
from riscv_tools.extensions.vhdl import profile_asserts, switch_of
from riscv_tools.memory_map.core import load_platform

# O que a DE0-CV precisa ligar para atender o RVI20U32.
_RVI20U32: dict[str, Any] = {
    "extensions": [
        "M",
        "Zca",
        "Zicntr",
        "Zihpm",
        "Zifencei",
        "Zicclsm",
        "Ztso",
        "Interrupts",
        "AccessFaults",
    ]
}


def _render(
    root: Path,
    core: dict[str, Any],
    overrides: dict[str, bool | int] | None = None,
) -> str:
    """O `config_pkg` da DE0-CV com as chaves de `core` trocadas."""
    path = write_de0cv(root, core)
    write_full_matrix(root / "Core/profiles/matrix.yaml")
    return render_variant(load_platform(path), path, root, overrides)


def test_rvi20u32_is_accepted_on_the_platform_of_today(
    tmp_path: Path,
) -> None:
    """A DE0-CV com as extensões do RVI20U32 o declara e confere."""
    text = _render(tmp_path, {**_RVI20U32, "riscv_profile": "rvi20u32"})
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
        ({}, {"RVE": True}, "RVI20U32 needs base I"),
        ({}, {"RV64": True}, "RVI20U32 needs XLEN 32"),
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
        _render(
            tmp_path,
            {**_RVI20U32, **core, "riscv_profile": "RVI20U32"},
            overrides,
        )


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
    text = profile_asserts(table, switch_of, "RV64", "RVE")
    check_in('assert ISA_PROFILE /= "TEST" or ISA_M', text)
    check_in('report "TEST exige M"', text)
    check_equal(TABLE.riscv_profile("RVI20U32").requires, ())
    check_in("Ztso", TABLE.riscv_profile("MC100-32").requires)


def test_the_rv32i_alone_meets_rvi20u32() -> None:
    """O RVI20U32 da especificação não obriga extensão alguma."""
    found = TABLE.check_riscv_profile("RVI20U32", 32, "I", set())
    check_equal(found, "RVI20U32")
