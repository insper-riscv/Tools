"""Regions of memory that Spike receives for a project."""

from typing import Any

import pytest
from support import check_equal

from riscv_tools.cli.toolchain import spike_target

RAM = (0x40000000, 0x1000)


def _config(**rom: int) -> dict[str, Any]:
    memory = {"rom_words": 0x400, "ram_base": RAM[0], "ram_words": 0x400}
    return {
        "memory": memory | rom,
        "emulator": {"spike_bin": "spike", "tohost_symbol": "tohost"},
        "toolchain": {"nm": "nm", "objcopy": "objcopy"},
    }


@pytest.mark.parametrize(
    ("rom", "expected"),
    [
        ({}, [(0, 0x1000)]),
        ({"rom_base": 0x1000}, [(0, 0x2000)]),
        ({"rom_base": 0x10000000}, [(0, 0x1000), (0x10000000, 0x1000)]),
        ({"rom_origin": 0x2000, "rom_base": 0x2000}, [(0x2000, 0x1000)]),
    ],
)
def test_the_rom_is_covered_where_it_is_linked(
    rom: dict[str, int], expected: list[tuple[int, int]]
) -> None:
    """Spike gets the ROM at its storage and at its address."""
    target = spike_target(_config(**rom), "rv32i")
    check_equal(target.mem_regions, [*expected, RAM])
