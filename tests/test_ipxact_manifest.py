"""Testes das seções IP-XACT do paths.yaml e do stub de fornecedor."""

from pathlib import Path

import pytest

from riscv_tools.ipxact.manifest import (
    exceptions,
    load_interfaces,
    manifest_problems,
)
from riscv_tools.ipxact.stub import entity_only, needs_vendor_library
from riscv_tools.tree_check.manifest import rule_manifest

GOOD = """\
ipxact:
  exceptions:
    sdram_ctrl: the limit calls a function
interfaces:
  generic_register:
    buses:
      - name: clock
        contract: clock
        role: target
        ports: {prefix: i_clk}
      - name: data
        contract: data
        role: initiator
        ports: {names: [i_d, o_d]}
    unbound:
      i_enable: strobe with no contract
"""


def _paths(tmp_path: Path, text: str) -> Path:
    """Grava um paths.yaml."""
    (tmp_path / "paths.yaml").write_text(text)
    return tmp_path


def test_sections_are_read(tmp_path: Path) -> None:
    """Exceções, barramentos e portas soltas saem como escritos."""
    root = _paths(tmp_path, GOOD)
    found_exceptions, problems_exceptions = exceptions(root)
    assert found_exceptions == {"sdram_ctrl": "the limit calls a function"}
    assert not problems_exceptions
    found, problems = load_interfaces(root)
    assert not problems
    entity = found["generic_register"]
    assert [bus.name for bus in entity.buses] == ["clock", "data"]
    assert entity.buses[0].prefix == "i_clk"
    assert entity.buses[1].names == ("i_d", "o_d")
    assert entity.unbound == {"i_enable": "strobe with no contract"}


def test_absent_sections_are_fine(tmp_path: Path) -> None:
    """Um repositório sem nenhuma das seções não tem problema."""
    assert not manifest_problems(_paths(tmp_path, "repository: X\n"))
    assert not manifest_problems(tmp_path / "nowhere")


def test_malformed_sections_are_reported(tmp_path: Path) -> None:
    """Cada malformação diz o lugar onde está."""
    bad = """\
ipxact:
  exceptions:
    a: ""
interfaces:
  e:
    buses:
      - {name: x, contract: c, role: nonsense, ports: {}}
      - {name: x, contract: c, role: target, ports: {prefix: p}}
    unbound: [oops]
  f: 3
"""
    text = " | ".join(manifest_problems(_paths(tmp_path, bad)))
    for part in (
        "ipxact.exceptions.a",
        "`role` is one of",
        "`ports` has a `prefix` or `names`",
        "interface x is declared twice",
        "interfaces.e.unbound",
        "interfaces.f",
    ):
        assert part in text


def test_tree_manifest_rule_reports_them(tmp_path: Path) -> None:
    """A regra manifest do check-tree inclui as seções IP-XACT."""
    root = _paths(
        tmp_path,
        "provides:\n  a:\n    sources: [src/a.vhd]\ninterfaces:\n  e: 3\n",
    )
    (root / "src").mkdir()
    (root / "src" / "a.vhd").write_text("")
    found = rule_manifest(root, "core", {})
    assert any(line.startswith("interfaces.e") for line in found), str(found)


def test_vendor_stub() -> None:
    """O stub mantém a entidade e os números de linha."""
    text = (
        "library ieee;\nlibrary altera_mf;\nuse altera_mf.all;\n"
        "entity e is\n  port (i : in bit);\nend entity;\n"
        "architecture rtl of e is\nbegin\nend architecture;\n"
    )
    assert needs_vendor_library(text)
    assert needs_vendor_library("library ieee;\nuse ieee.all;\n") is False
    reduced = entity_only(text)
    assert len(reduced.split("\n")) == len(text.split("\n"))
    assert "-- library altera_mf;" in reduced
    assert "-- use altera_mf.all;" in reduced
    assert "end entity;" in reduced
    assert "architecture" not in reduced


@pytest.mark.parametrize(
    ("body", "part"),
    [
        ("{buses: null}", "`buses` is a list"),
        ("{buses: clock}", "`buses` is a list"),
        (
            "{buses: [{name: a, contract: c, role: target, ports: {names: "
            "null}}]}",
            "`ports.names` is a list",
        ),
        (
            "{buses: [{name: a, contract: c, role: target, ports: {names: "
            "i_clk}}]}",
            "`ports.names` is a list",
        ),
    ],
)
def test_a_value_that_is_not_a_list_is_reported(
    tmp_path: Path, body: str, part: str
) -> None:
    """Nulo ou texto não quebra a leitura nem se divide em letras."""
    root = _paths(tmp_path, f"interfaces:\n  e: {body}\n")
    found, problems = load_interfaces(root)
    assert part in " | ".join(problems)
    assert not [bus.names for bus in found["e"].buses if bus.names]
