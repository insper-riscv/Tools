"""Testes da extensão Sdext na tabela e na conferência da plataforma."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import check, check_equal, check_in, profile_matrix

from riscv_tools.extensions import TABLE
from riscv_tools.extensions.sync import SECTIONS
from riscv_tools.extensions.vhdl import (
    constant_of,
    declarations,
    isa_string_lines,
    rule_asserts,
)
from riscv_tools.memory_map import load_platform, set_override


@pytest.fixture(autouse=True)
def _no_override() -> None:
    """Start each test without `--profile`."""
    set_override(None)


def _load(root: Path, extensions: list[str]) -> dict[str, Any]:
    """Escreve uma plataforma RV32I com as extensões e a carrega."""
    matrix = profile_matrix("rv32i")
    (root / "matrix.yaml").write_text(yaml.safe_dump(matrix))
    core = {"xlen": 32, "base": "I", "extensions": extensions}
    path = root / "platform.yaml"
    path.write_text(yaml.safe_dump({"core": core, "profiles": "matrix.yaml"}))
    return load_platform(path)


def test_the_config_pkg_declares_and_checks_sdext() -> None:
    """A constante, o nome na ISA e o assert saem da tabela."""
    check("control" in SECTIONS, "the section exists")
    text = declarations(TABLE, "control", constant_of, lambda _: "false")
    check_in("constant ISA_SDEXT", text)
    check_in("exige ISA_ZICSR", text)
    names = isa_string_lines(TABLE, constant_of)
    check_in('add_if(ISA_SDEXT, "_sdext");', names)
    check_in("not ISA_SDEXT or ISA_ZICSR", rule_asserts(TABLE, constant_of))


def test_sdext_is_an_extra_of_the_platform(tmp_path: Path) -> None:
    """A plataforma liga a Sdext por cima do perfil com Zicsr."""
    platform = _load(tmp_path, ["Zicsr", "Sdext"])
    check_equal(platform["profile"], "rv32i_zicsr")
    check_equal(platform["extras"], ["Sdext"])


def test_sdext_without_zicsr_is_refused(tmp_path: Path) -> None:
    """A dependência é conferida antes de gerar qualquer arquivo."""
    with pytest.raises(ValueError, match="Sdext needs Zicsr"):
        _load(tmp_path, ["Sdext"])
