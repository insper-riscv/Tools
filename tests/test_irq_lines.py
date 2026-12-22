"""Linhas do PLIC passadas como generics `*_irq_id`."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from support import check_equal

from riscv_tools.interrupt_map.irq_lines import listed_lines
from riscv_tools.rtl_names import RtlNames
from riscv_tools.sim_runner.generics import to_declared
from riscv_tools.top_generator.generics import irq_generics
from riscv_tools.top_generator.spec import TopSpec

_PLATFORM: dict[str, Any] = {
    "interrupts": {
        "sources": [
            {"name": "UART_JTAG", "id": 5},
            {"name": "FLASH", "id": 6},
            {"name": "OUTRA", "id": 7},
        ]
    }
}


def _rtl(tmp_path: Path, generics: str) -> RtlNames:
    """Escreve um projeto com um `soc` que declara os generics."""
    (tmp_path / "soc.vhd").write_text(
        f"entity soc is\n    generic (\n{generics}\n    );\nend entity;\n"
    )
    (tmp_path / "paths.yaml").write_text(
        "repository: Platform\nprovides:\n  soc:\n    requires: []\n"
        "    sources: [soc.vhd]\n"
    )
    return RtlNames(tmp_path)


def _spec() -> TopSpec:
    """Faz o papel do topo, do qual as linhas só leem a plataforma."""
    return cast(TopSpec, SimpleNamespace(platform=_PLATFORM))


def test_only_the_listed_sources_give_a_line() -> None:
    """Uma fonte que a plataforma não lista fica no padrão do RTL."""
    check_equal(
        listed_lines(_PLATFORM),
        {"uart_jtag_irq_id": 5, "flash_ctrl_irq_id": 6},
    )
    check_equal(listed_lines({}), {})


def test_the_top_passes_what_the_soc_declares(tmp_path: Path) -> None:
    """Um SoC sem o generic não o recebe."""
    rtl = _rtl(tmp_path, "        uart_jtag_irq_id : natural := 2")
    check_equal(
        irq_generics(_spec(), rtl), ["uart_jtag_irq_id => IRQ_UART_JTAG"]
    )
    check_equal(irq_generics(_spec(), RtlNames()), [])


def test_the_simulation_drops_an_undeclared_line() -> None:
    """O toplevel anterior, ou desconhecido, não recebe a linha."""
    parameters = {"flash_ctrl_irq_id": "6", "instr_addr_width": "13"}
    check_equal(
        to_declared(parameters, {"instr_addr_width"}),
        {"instr_addr_width": "13"},
    )
    check_equal(to_declared(parameters, None), {"instr_addr_width": "13"})
    check_equal(to_declared(parameters, {"flash_ctrl_irq_id"}), parameters)
