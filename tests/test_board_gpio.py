"""O GPIO de expansão liga o MMIO aos pinos físicos da placa."""

from dataclasses import replace
from typing import Any

import pytest
from multifpga_support import inputs_of
from support import check, check_equal, check_in

from riscv_tools.board_clocks import clock_plan
from riscv_tools.board_inputs import InputError
from riscv_tools.board_ports import build_ports
from riscv_tools.memory_map.external import vhdl_lines
from riscv_tools.top_generator.external import external_top
from riscv_tools.top_generator.spec import TopSpec


def make_spec(
    groups: list[list[int]] | None = None,
    second: list[list[int]] | None = None,
) -> TopSpec:
    """Monta um papel de expansão de quatro pinos da placa fixture."""
    inputs = inputs_of("de0-cv")
    item: dict[str, Any] = {
        "name": "MOTOR",
        "kind": "gpio",
        "roles": ["gpio"],
        "base": 0x80001000,
        "size": 128,
        "groups": groups or [[0, 2], [1, 3]],
    }
    peripherals = [*inputs.platform["peripherals"], item]
    if second is not None:
        peripherals.append(
            {**item, "name": "SECOND", "base": 0x80001200, "groups": second}
        )
    board = {
        **inputs.board,
        "io": {
            **inputs.board["io"],
            "gpio": {
                "groups": ["GPIO_0[3:0]"],
                "signals": "GPIO_0[3:0]",
                "bidirectional": True,
            },
        },
    }
    signals = dict(inputs.signals)
    for i in range(4):
        signals[f"GPIO_0[{i}]"] = replace(
            signals[f"SW[{i}]"], name=f"GPIO_0[{i}]", direction="inout"
        )
    inputs = replace(
        inputs,
        board=board,
        signals=signals,
        platform={**inputs.platform, "peripherals": peripherals},
    )
    ports = build_ports(inputs).ports
    return TopSpec(
        inputs.platform, clock_plan(inputs), ports, "pll", "top", {}
    )


def test_board_exports_expansion_ports_and_register_bank() -> None:
    """O banco de registradores deve acionar portas físicas de GPIO."""
    spec = make_spec()
    check(
        any(p.name == "GPIO_0" and p.direction == "inout" for p in spec.ports)
    )
    top = external_top(spec)
    body = "\n".join(top.body)
    check_in("entity work.gpio", body)
    check_in('group_sizes => x"0202"', body)
    check_in('group_members => x"03010200"', body)
    check_in("io_gpio_pins(3 downto 0) => GPIO_0", body)
    check_in("ext_we(MOTOR_EXT_POS)", body)
    check_in(
        "ext_rdata(32 * MOTOR_EXT_POS + 31 downto 32 * MOTOR_EXT_POS)", body
    )
    check_in("ext_addr_width => 5", top.generics)
    check_in("MOTOR_INDEX", vhdl_lines(spec.platform))
    check_in("MOTOR_EXT_POS", vhdl_lines(spec.platform))


def test_out_of_range_pin_is_rejected() -> None:
    """Um grupo não pode apontar para um pino físico inexistente."""
    with pytest.raises(InputError, match="invalid groups"):
        external_top(make_spec([[4]]))


def test_duplicate_pin_between_blocks_is_rejected() -> None:
    """Dois bancos não podem acionar o mesmo pino físico."""
    with pytest.raises(InputError, match="same physical pin"):
        external_top(make_spec([[0, 1]], [[1, 2]]))


def test_disjoint_banks_share_one_physical_port_without_duplicate_ports() -> (
    None
):
    """Bancos MMIO disjuntos dividem uma só declaração de porta."""
    spec = make_spec([[0, 1]], [[2, 3]])
    check_equal(sum(p.name == "GPIO_0" for p in spec.ports), 1)
    body = "\n".join(external_top(spec).body)
    check_in("motor_gpio_inst", body)
    check_in("second_gpio_inst", body)
    check_in("ext_we(SECOND_EXT_POS)", body)


def _loose_pins() -> TopSpec:
    """Monta um papel de pinos escalares, um indexado e um entrada."""
    inputs = inputs_of("de0-cv")
    item: dict[str, Any] = {
        "name": "PEX",
        "kind": "gpio",
        "roles": ["gpio"],
        "base": 0x80001000,
        "size": 64,
        "groups": [[0, 1, 2]],
    }
    names = ["bMKR_D[12]", "bPEX_PIN6", "iPEX_PIN11"]
    role = {"signals": names[0], "groups": names, "bidirectional": True}
    signals = dict(inputs.signals)
    for i, name in enumerate(names):
        signals[name] = replace(
            signals[f"SW[{i}]"],
            name=name,
            direction="in" if name.startswith("i") else "inout",
        )
    inputs = replace(
        inputs,
        board={**inputs.board, "io": {**inputs.board["io"], "gpio": role}},
        signals=signals,
        platform={
            **inputs.platform,
            "peripherals": [*inputs.platform["peripherals"], item],
        },
    )
    ports = build_ports(inputs).ports
    return TopSpec(
        inputs.platform, clock_plan(inputs), ports, "pll", "top", {}
    )


def test_scalar_and_input_only_pins_join_the_bank() -> None:
    """Portas escalares ligam bit a bit e as entradas só são lidas."""
    spec = _loose_pins()
    found = {p.name: p.direction for p in spec.ports if p.role == "gpio"}
    check_equal(
        found,
        {"bMKR_D_12": "inout", "bPEX_PIN6": "inout", "iPEX_PIN11": "in"},
    )
    top = external_top(spec)
    body = "\n".join(top.body)
    check_in("io_gpio_pins(0) => bMKR_D_12", body)
    check_in("io_gpio_pins(2) => pex_ipex_pin11_pad", body)
    check_in("pex_ipex_pin11_pad <= iPEX_PIN11;", body)
    check_in('pin_dirs => "010000"', body)
    check_in("signal pex_ipex_pin11_pad : std_logic;", "\n".join(top.signals))


def _shared_pin(groups: list[list[int]]) -> TopSpec:
    """Monta um papel de quatro pinos com o 2 de clock de um PS/2."""
    spec_inputs = inputs_of("de0-cv")
    signals = dict(spec_inputs.signals)
    for i in range(4):
        signals[f"GPIO_0[{i}]"] = replace(
            signals[f"SW[{i}]"], name=f"GPIO_0[{i}]", direction="inout"
        )
    signals["KBD_DAT"] = replace(signals["SW[4]"], name="KBD_DAT")
    role = {
        "signals": "GPIO_0[3:0]",
        "groups": ["GPIO_0[3:0]"],
        "bidirectional": True,
    }
    items: list[dict[str, Any]] = [
        {
            "name": "BANK",
            "kind": "gpio",
            "roles": ["gpio"],
            "base": 0x80001000,
            "size": 64,
            "groups": groups,
        },
        {"name": "KBD", "kind": "ps2", "base": 0x80007000, "size": 16},
    ]
    inputs = replace(
        spec_inputs,
        board={
            **spec_inputs.board,
            "io": {**spec_inputs.board["io"], "gpio": role},
            "buses": {
                "ps2": [{"pins": {"clk": "GPIO_0[2]", "dat": "KBD_DAT"}}]
            },
        },
        signals=signals,
        platform={
            **spec_inputs.platform,
            "peripherals": [*spec_inputs.platform["peripherals"], *items],
        },
    )
    ports = build_ports(inputs).ports
    return TopSpec(
        inputs.platform, clock_plan(inputs), ports, "pll", "top", {}
    )


def test_a_pin_of_a_peripheral_leaves_the_bank() -> None:
    """O banco mantém a numeração e não aciona aquele pino."""
    spec = _shared_pin([[0, 1], [3]])
    held = {p.name: p.alias for p in spec.ports if p.role == "gpio"}
    check_equal(held["GPIO_0_2"], "open")
    check_equal(held["GPIO_0_3"], "")
    body = "\n".join(external_top(spec).body)
    check_in("io_gpio_pins(3) => GPIO_0_3", body)
    check_in("io_gpio_pins(2) => bank_gpio_0_2_pad", body)
    check_in('pin_dirs => "00010000"', body)
    with pytest.raises(InputError, match="used by an external peripheral"):
        external_top(_shared_pin([[0, 1, 2]]))
