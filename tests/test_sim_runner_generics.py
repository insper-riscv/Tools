"""Testes dos generics que a simulação passa ao topo."""

from pathlib import Path

import pytest
from support import check_equal, check_is

from riscv_tools.sim_runner.generics import (
    declared_generics,
    without_undeclared_off,
)
from riscv_tools.sim_runner.sim_sources import sim_sources

_TOP = """\
-- generic (ghost : string);
entity top is
    generic (
        boot_file, other_file : string  := "a.hex";  -- a comment
        width                 : natural := 8;
        enabled               : boolean := true
    );
    port (
        i_clk : in std_logic
    );
end entity top;
"""


def _write(tmp_path: Path, name: str, text: str) -> str:
    """Grava um arquivo VHDL e devolve o caminho."""
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def test_the_generics_of_the_toplevel_are_listed_in_lowercase(
    tmp_path: Path,
) -> None:
    """Listas com vírgula contam, comentários e a port não."""
    top = _write(tmp_path, "top.vhd", _TOP)
    check_equal(
        declared_generics([top], "TOP"),
        {"boot_file", "other_file", "width", "enabled"},
    )


def test_a_toplevel_that_is_in_no_file_is_unknown(tmp_path: Path) -> None:
    """Nada se presume de uma entidade que nenhum fonte declara."""
    other = _write(tmp_path, "other.vhd", "entity other is end entity other;")
    check_is(declared_generics([other, "missing.vhd"], "top"), None)


def test_an_off_parameter_that_the_toplevel_lacks_is_not_passed() -> None:
    """`INSTR_FILE: false` fica fora de um topo sem ele."""
    declared = {"width", "enabled"}
    passed = without_undeclared_off(
        {"INSTR_FILE": False, "instr_addr_width": "false", "width": 16},
        declared,
    )
    check_equal(passed, {"width": 16})


def test_an_off_parameter_that_the_toplevel_has_is_passed() -> None:
    """Um generic booleano em false é um valor do generic."""
    declared = {"enabled", "width"}
    passed = without_undeclared_off({"ENABLED": False, "width": 4}, declared)
    check_equal(passed, {"ENABLED": False, "width": 4})


def test_an_enabled_parameter_is_always_passed() -> None:
    """O GHDL acusa um generic ligado que o topo não tem."""
    passed = without_undeclared_off({"INSTR_FILE": "x.hex"}, {"width"})
    check_equal(passed, {"INSTR_FILE": "x.hex"})


@pytest.mark.parametrize(
    "section", [{}, {"vhdl_sources": None, "targets": []}]
)
def test_a_sim_section_without_sources_is_refused(
    tmp_path: Path, section: dict[str, object]
) -> None:
    """A falta das fontes é um erro com o nome das chaves."""
    with pytest.raises(ValueError, match=r"sim\.vhdl_sources"):
        sim_sources(section, tmp_path)


def test_without_the_top_generics_every_parameter_is_passed() -> None:
    """Generics desconhecidos do topo mantêm o comportamento antigo."""
    parameters = {"INSTR_FILE": False, "width": 1}
    check_equal(without_undeclared_off(parameters, None), parameters)
