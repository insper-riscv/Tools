"""Testes das listas de segmentos da memória e do envelope delas."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import check_equal

from riscv_tools.memory_map import load_platform
from riscv_tools.memory_map.layout import to_layout
from riscv_tools.memory_map.segments import SEGMENTS_KEY, envelope

INSTRUCTIONS: dict[str, Any] = {
    "type": "sdram",
    "base": 0x1000,
    "size": "60K",
    "offset": 0x1000,
    "on_bus": True,
}
DATA: dict[str, Any] = {
    "type": "sdram",
    "base": 0x40000000,
    "size": "32M",
    "offset": "32M",
    "on_bus": True,
}


def _load(root: Path) -> dict[str, Any]:
    """Grava uma plataforma de um segmento por lado e a lê."""
    memory = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [INSTRUCTIONS],
        "data": [DATA],
    }
    path = root / "platform.yaml"
    path.write_text(yaml.safe_dump({"memory": memory}, sort_keys=False))
    return load_platform(path)


def test_the_platform_keeps_the_segments_of_each_side(
    tmp_path: Path,
) -> None:
    """As listas ficam como foram escritas, e as regiões vêm delas."""
    platform = _load(tmp_path)
    check_equal(
        platform[SEGMENTS_KEY],
        {"instructions": [INSTRUCTIONS], "data": [DATA]},
    )
    check_equal(
        platform["regions"][1],
        {
            "name": "INSTR",
            "base": 0x1000,
            "size": "60K",
            "offset": 0x1000,
            "kind": "rom",
            "exec": True,
        },
    )
    check_equal(
        platform["regions"][2],
        {
            "name": "DATA",
            "base": 0x40000000,
            "size": "32M",
            "offset": "32M",
            "kind": "ram",
        },
    )


def test_the_block_form_does_not_carry_the_internal_key(
    tmp_path: Path,
) -> None:
    """A volta ao formato do arquivo reescreve as listas em `memory`."""
    written = to_layout(_load(tmp_path))
    check_equal(SEGMENTS_KEY in written, False)
    check_equal(written["memory"]["data"], [DATA])


def test_contiguous_segments_make_one_range() -> None:
    """A base é a do primeiro, o tamanho é a soma e não há `offset`."""
    listed = [
        {"base": "0x1000", "size": "60K", "offset": 0},
        {"base": 0x10000, "size": "64K"},
    ]
    check_equal(
        envelope(listed, "instructions"),
        {"base": "0x1000", "size": 124 * 1024},
    )


@pytest.mark.parametrize("base", [0x10000, 0x20000])
def test_a_gap_is_a_hole_and_the_envelope_covers_it(base: int) -> None:
    """Os dados não precisam de endereços seguidos."""
    listed = [
        {"base": 0x1000, "size": "60K"},
        {"base": base, "size": "64K"},
    ]
    check_equal(
        envelope(listed, "data"),
        {"base": 0x1000, "size": base + 0x10000 - 0x1000},
    )
