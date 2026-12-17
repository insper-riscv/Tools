"""Testes dos parâmetros de circuito de `core.parameters`."""

from pathlib import Path
from typing import Any

import pytest
from support import check_in, write_de0cv

from riscv_tools.memory_map.config_pkg import render_variant
from riscv_tools.memory_map.core import load_platform


def _render(
    root: Path,
    parameters: Any,
    overrides: dict[str, bool | int | str] | None = None,
) -> str:
    """O `config_pkg` da DE0-CV com `core.parameters`."""
    path = write_de0cv(root, {"parameters": parameters})
    return render_variant(load_platform(path), path, root, overrides)


def test_the_platform_chooses_the_circuit(tmp_path: Path) -> None:
    """Cada parâmetro escrito vira a constante do pacote."""
    chosen = {
        "MUL_IMPL": "ASIC_TREE",
        "MUL_RADIX": 4,
        "MUL_STAGES": 3,
        "DIV_RADIX": 4,
    }
    text = _render(tmp_path, chosen)
    check_in("constant MUL_IMPL   : mul_impl_t := ASIC_TREE;", text)
    check_in("constant MUL_RADIX  : natural := 4;", text)
    check_in("constant MUL_STAGES : natural := 3;", text)
    check_in("constant DIV_RADIX  : natural := 4;", text)


def test_set_wins_over_the_platform(tmp_path: Path) -> None:
    """Uma variante de `--set` troca o valor da plataforma."""
    text = _render(
        tmp_path, {"MUL_IMPL": "ASIC_TREE"}, {"MUL_IMPL": "ASIC_SYNTH"}
    )
    check_in("constant MUL_IMPL   : mul_impl_t := ASIC_SYNTH;", text)


@pytest.mark.parametrize(
    ("parameters", "message"),
    [
        ({"MUL_RADIX": 4}, "MUL_RADIX 4 exige"),
        ({"MUL_STAGES": 1}, "MUL_STAGES diferente"),
        ({"DIV_RADIX": 8}, "DIV_RADIX accepts"),
        ({"MUL_WIDTH": 8}, "unknown names"),
        ({"PRIV_PMP_ENTRIES": 16}, "unknown names"),
        (["MUL_IMPL"], "must be a mapping"),
    ],
)
def test_a_bad_choice_is_refused(
    tmp_path: Path, parameters: Any, message: str
) -> None:
    """O Tools recusa o que o `check_config` recusaria."""
    with pytest.raises(ValueError, match=message):
        _render(tmp_path, parameters)
