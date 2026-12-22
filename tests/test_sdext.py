"""Testes da extensão Sdext na tabela e na conferência da plataforma."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import profile_matrix, set_override

from riscv_tools.extensions import TABLE
from riscv_tools.extensions.sync import SECTIONS
from riscv_tools.extensions.vhdl import (
    constant_of,
    declarations,
    isa_string_lines,
    rule_asserts,
)
from riscv_tools.memory_map import load_platform


@pytest.fixture(autouse=True)
def _no_override() -> None:
    """Começa cada teste sem `--profile`."""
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
    assert "control" in SECTIONS, "the section exists"
    text = declarations(TABLE, "control", constant_of, lambda _: "false")
    assert "constant ISA_SDEXT" in text
    assert "exige ISA_ZICSR" in text
    names = isa_string_lines(TABLE, constant_of)
    assert 'add_if(ISA_SDEXT, "_sdext");' in names
    assert "not ISA_SDEXT or ISA_ZICSR" in rule_asserts(TABLE, constant_of)


def test_a_platform_turns_the_debug_extensions_on(tmp_path: Path) -> None:
    """A Sdext e a Sdtrig têm hardware no núcleo."""
    platform = _load(tmp_path, ["Zicsr", "Sdext", "Sdtrig"])
    assert "Sdtrig" in platform["core"]["extensions"]
