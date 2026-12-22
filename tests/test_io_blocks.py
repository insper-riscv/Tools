"""Os blocos de LEDs, chaves, botões e display chegam aos pinos."""

from dataclasses import replace
from typing import Any

import pytest
from multifpga_support import inputs_of

from riscv_tools.board_clocks import clock_plan
from riscv_tools.board_inputs import InputError
from riscv_tools.board_ports import build_ports
from riscv_tools.memory_map.external import vhdl_lines
from riscv_tools.top_generator.external import external_top
from riscv_tools.top_generator.spec import TopSpec, soc_role_ports

BLOCKS: list[dict[str, Any]] = [
    {
        "name": "LEDS",
        "kind": "gpio",
        "roles": ["leds"],
        "base": 0x80002000,
        "size": 1024,
        "groups": [[n] for n in range(10)],
    },
    {
        "name": "SWITCHES",
        "kind": "gpio",
        "roles": ["switches"],
        "base": 0x80003000,
        "size": 64,
        "groups": [list(range(10))],
    },
    {
        "name": "DISPLAY",
        "kind": "seg_display",
        "base": 0x80005000,
        "size": 64,
        "groups": [list(range(6))],
    },
]


def _spec(*extra: dict[str, Any]) -> TopSpec:
    """Monta o topo da DE0-CV com os blocos e sem `io`."""
    inputs = inputs_of("de0-cv")
    others = [
        item
        for item in inputs.platform["peripherals"]
        if item["name"] not in ("DISPLAY", "SWITCHES", "KEYS")
    ]
    platform: dict[str, Any] = {
        **inputs.platform,
        "io": {},
        "peripherals": [*others, *BLOCKS, *extra],
    }
    inputs = replace(inputs, platform=platform)
    return TopSpec(
        platform,
        clock_plan(inputs),
        build_ports(inputs).ports,
        "pll",
        "top",
        {},
    )


def test_the_blocks_bring_their_board_ports() -> None:
    """Sem `io`, os pinos dos papéis ainda entram no topo."""
    names = {port.name for port in _spec().ports}
    for name in ("LEDR", "SW", "HEX0", "HEX5"):
        assert name in names
    assert "KEY" not in names, "no block asks for the keys"


def test_the_blocks_own_their_pins() -> None:
    """O SoC não dirige os pinos que um bloco usa."""
    spec = _spec()
    for role in ("leds", "switches", "display"):
        assert not soc_role_ports(spec, role)


def test_each_block_is_an_instance_on_the_external_bus() -> None:
    """GPIO para LEDs e chaves, e o registrador dos displays."""
    spec = _spec()
    top = external_top(spec)
    body = "\n".join(top.body)
    assert "leds_inst : entity work.gpio" in body
    assert "LEDR <= leds_ledr_pad;" in body
    assert "switches_sw_pad <= SW;" in body
    assert f'pin_dirs => "{"10" * 10}"' in body
    assert f'pin_dirs => "{"01" * 10}"' in body
    assert "display_inst : entity work.seg_display" in body
    assert "active_low => true" in body
    assert "HEX1 <= display_segments(13 downto 7);" in body
    assert "i_address => ext_addr(7 downto 0)" in body
    assert "ext_addr_width => 8" in top.generics
    constants = vhdl_lines(spec.platform)
    for name in ("LEDS", "SWITCHES", "DISPLAY"):
        assert f"{name}_EXT_POS" in constants
    assert "display_hex" not in body


def test_two_blocks_cannot_drive_one_role() -> None:
    """Cada papel tem um dono."""
    second = {**BLOCKS[0], "name": "MORE", "base": 0x80002400}
    with pytest.raises(InputError, match="already uses the role leds"):
        external_top(_spec(second))
