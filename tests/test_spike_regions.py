"""As regiões de memória que o Spike recebe de um projeto."""

from typing import Any

import pytest
from support import check_equal

from riscv_tools.cli.toolchain import spike_target

DATA = (0x40000000, 0x1000)


def _config(**rom: int) -> dict[str, Any]:
    memory = {"instr_words": 0x400, "data_base": DATA[0], "data_words": 0x400}
    return {
        "memory": memory | rom,
        "emulator": {"spike_bin": "spike", "tohost_symbol": "tohost"},
        "toolchain": {"nm": "nm", "objcopy": "objcopy"},
    }


@pytest.mark.parametrize(
    ("instr", "expected"),
    [
        ({}, [(0, 0x1000)]),
        ({"instr_base": 0x1000}, [(0, 0x2000)]),
        ({"instr_base": 0x10000000}, [(0, 0x1000), (0x10000000, 0x1000)]),
        ({"instr_origin": 0x2000, "instr_base": 0x2000}, [(0x2000, 0x1000)]),
    ],
)
def test_the_instruction_memory_is_covered_where_it_is_linked(
    instr: dict[str, int], expected: list[tuple[int, int]]
) -> None:
    """O Spike recebe a ROM no armazenamento e no endereço dela."""
    target = spike_target(_config(**instr), "rv32i")
    check_equal(target.mem_regions, [*expected, DATA])
