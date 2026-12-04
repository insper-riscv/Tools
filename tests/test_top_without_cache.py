"""Tests of a top without a cache and of a NOR without FLASH_CTRL."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import platform_file, top_of
from support import check_in, check_not_in

from riscv_tools.board_inputs import InputError


def _top(
    tmp_path: Path,
    board: str,
    uncached: tuple[str, ...] = (),
    clocks: dict[str, Any] | None = None,
    peripherals: dict[str, Any] | None = None,
) -> str:
    """Generate the top of a board fixture with parts changed."""
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    for side in uncached:
        del platform["memory"][side][0]["cache"]
    platform["clocks"].update(clocks or {})
    platform.setdefault("peripherals", {}).update(peripherals or {})
    return top_of(tmp_path, platform)[0]


def test_a_top_without_data_cache_has_no_bypass_page(tmp_path: Path) -> None:
    """The SoC refuses the bypass page without a data cache."""
    top = _top(tmp_path, "de0-cv", uncached=("data",))
    check_not_in("has_dcache_bypass", top)
    check_not_in("bypass_page", top)
    check_in("fast_icache_select => true", top)


def test_a_top_without_instruction_cache_has_no_fast_select(
    tmp_path: Path,
) -> None:
    """The SoC refuses the fast selection without its cache."""
    top = _top(tmp_path, "de0-cv", uncached=("instructions",))
    check_not_in("fast_icache_select", top)
    check_not_in("early_fetch_addr", top)
    check_in("has_dcache_bypass => true", top)


def test_aligned_fetch_without_instruction_cache_is_refused(
    tmp_path: Path,
) -> None:
    """Without the cache the fetch memories need their own phase."""
    aligned = {"core": {"mhz": 76.923077, "phase_ps": 0}}
    with pytest.raises(InputError, match="needs an instruction cache"):
        _top(tmp_path, "de0-cv", uncached=("instructions",), clocks=aligned)


def test_a_nor_without_flash_ctrl_ties_the_commands(tmp_path: Path) -> None:
    """No command input of the NOR controller is left without driver."""
    top = _top(tmp_path, "de2-115")
    check_in("nor_ctrl_inst : entity work.nor_flash_ctrl", top)
    for driver in (
        "fcmd_valid <= '0';",
        "fcmd_op <= (others => '0');",
        "fcmd_addr <= (others => '0');",
        "fcmd_buf_data <= (others => '0');",
    ):
        check_in(driver, top)


def test_a_nor_with_flash_ctrl_is_driven_by_the_soc(tmp_path: Path) -> None:
    """With the controller the SoC alone drives the commands."""
    ctrl = {"FLASH_CTRL": {"base": 0xB0000000, "size": 16}}
    top = _top(tmp_path, "de2-115", peripherals=ctrl)
    check_in("o_flash_cmd_valid => fcmd_valid", top)
    check_not_in("fcmd_valid <= '0';", top)
