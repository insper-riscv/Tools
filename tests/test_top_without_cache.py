"""Testes de um topo sem cache e de uma NOR sem FLASH_CTRL."""

from pathlib import Path
from typing import Any

import yaml
from multifpga_support import platform_file, top_of


def _top(
    tmp_path: Path,
    board: str,
    uncached: tuple[str, ...] = (),
    clocks: dict[str, Any] | None = None,
    peripherals: dict[str, Any] | None = None,
) -> str:
    """Gera o topo de uma fixture de placa com partes trocadas."""
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    for side in uncached:
        del platform["memory"][side][0]["cache"]
    platform["clocks"].update(clocks or {})
    platform.setdefault("peripherals", {}).update(peripherals or {})
    return top_of(tmp_path, platform)[0]


def test_a_top_without_data_cache_has_no_bypass_page(tmp_path: Path) -> None:
    """O SoC recusa a página de desvio sem cache de dados."""
    top = _top(tmp_path, "de0-cv", uncached=("data",))
    assert "mem_l1d_bypass" not in top
    assert "mem_l1d_bypass_page" not in top
    assert "fast_mem_l1i_select => true" in top


def test_a_top_without_instruction_cache_has_no_fast_select(
    tmp_path: Path,
) -> None:
    """O SoC recusa a seleção rápida sem a cache."""
    top = _top(tmp_path, "de0-cv", uncached=("instructions",))
    assert "fast_mem_l1i_select" not in top
    assert "early_fetch_addr" not in top
    assert "mem_l1d_bypass => true" in top


def test_aligned_fetch_without_instruction_cache_reads_ahead(
    tmp_path: Path,
) -> None:
    """A memória de boot lê o próximo PC com ou sem cache."""
    aligned = {"core": {"mhz": 76.923077, "phase_ps": 0}}
    top = _top(tmp_path, "de0-cv", uncached=("instructions",), clocks=aligned)
    assert "early_fetch_addr => true" in top
    assert "fast_mem_l1i_select" not in top


def test_a_nor_without_flash_ctrl_ties_the_commands(tmp_path: Path) -> None:
    """Nenhuma entrada de comando do controlador NOR fica solta."""
    top = _top(tmp_path, "de2-115")
    assert "nor_ctrl_inst : entity work.nor_flash_ctrl" in top
    for driver in (
        "fcmd_valid <= '0';",
        "fcmd_op <= (others => '0');",
        "fcmd_addr <= (others => '0');",
        "fcmd_buf_data <= (others => '0');",
    ):
        assert driver in top


def test_a_nor_with_flash_ctrl_is_driven_by_the_soc(tmp_path: Path) -> None:
    """Com o controlador, só o SoC dirige os comandos."""
    ctrl = {"FLASH_CTRL": {"base": 0xB0000000, "size": 16}}
    top = _top(tmp_path, "de2-115", peripherals=ctrl)
    assert "o_flash_cmd_valid => fcmd_valid" in top
    assert "fcmd_valid <= '0';" not in top
