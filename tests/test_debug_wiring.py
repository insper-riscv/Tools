"""JTAG, trace e janelas de trace do `platform.yaml` ao topo."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import (
    inputs_of,
    platform_file,
    top_of,
    with_platform,
)
from support import check, check_equal, check_in, check_not_in

from riscv_tools.board_inputs import BoardInputs, InputError
from riscv_tools.board_ports import build_ports
from riscv_tools.board_ports.debug import DEBUG_PORTS
from riscv_tools.memory_map import trace_windows
from riscv_tools.sdc_generator.debug import debug_clock, debug_section

_PINS = {
    "jtag": {
        "tck": "GPIO_0[0]",
        "tms": "GPIO_0[1]",
        "tdi": "GPIO_0[2]",
        "tdo": "GPIO_0[3]",
        "trst_n": "GPIO_0[4]",
    },
    "trace": {"clk": "GPIO_0[5]", "data": "GPIO_0[9:6]"},
}
_WINDOW = {"base": "0x80000000", "size": "4K"}


def _debug_inputs() -> BoardInputs:
    """Dê a DE0-CV de fixture com JTAG e trace nos pinos."""
    return with_platform(inputs_of("de0-cv"), debug_pins=_PINS)


def test_each_key_is_a_port_of_the_top() -> None:
    """A direção é a da chave, e o trace de dados é um vetor."""
    ports = {
        p.pin: p
        for p in build_ports(_debug_inputs()).ports
        if p.role == "debug"
    }
    check_equal(sorted(ports), sorted(DEBUG_PORTS))
    check_equal(ports["jtag.tdo"].direction, "out")
    check_equal(ports["jtag.tck"].direction, "in")
    check(ports["trace.data"].vector, "trace.data is a vector")
    check_equal(ports["trace.data"].width, 4)


@pytest.mark.parametrize(
    ("written", "asked"), [("LEDR[0]", "LEDR0"), ("LEDR0", "LEDR[0]")]
)
def test_a_debug_pin_takes_either_spelling(written: str, asked: str) -> None:
    """A grafia do `debug_pins` não precisa ser a do `pins.yaml`."""
    inputs = inputs_of("de0-cv")
    signals = dict(inputs.signals)
    found = signals.pop("LEDR[0]")
    signals[written] = replace(found, name=written)
    platform = dict(inputs.platform) | {"debug_pins": {"jtag": {"tdo": asked}}}
    ports = build_ports(
        replace(inputs, signals=signals, platform=platform)
    ).ports
    (port,) = [p for p in ports if p.role == "debug"]
    check_equal([s.name for s in port.signals], [written])


def test_the_constraints_clock_tck_and_leave_the_trace_free() -> None:
    """O TCK é um relógio, e o trace não tem requisito de saída."""
    ports = build_ports(_debug_inputs()).ports
    check_in("create_clock -name dbg_tck", "\n".join(debug_clock(ports)))
    text = "\n".join(debug_section(ports, "20"))
    check_in("set_input_delay -clock dbg_tck", text)
    check_in("set_false_path -to [get_ports {TRC_DATA[*]}]", text)
    check_in("set_false_path -from [get_ports {DBG_TRST_N}]", text)


def test_without_debug_pins_there_is_nothing() -> None:
    """Uma plataforma sem `debug_pins` não muda."""
    ports = build_ports(inputs_of("de0-cv")).ports
    check_equal(debug_clock(ports), [])
    check_equal(debug_section(ports, "20"), [])


def test_the_top_wires_the_soc(tmp_path: Path) -> None:
    """Os pinos e os índices das janelas chegam ao `soc`."""
    platform = yaml.safe_load(platform_file("de0-cv").read_text("utf-8"))
    platform["debug_pins"] = _PINS
    platform["peripherals"].update(
        {
            "TRACE_ENCODER": {"base": 0xE1000000, "size": "4K"},
            "TRACE_FUNNEL": {"base": 0xE1001000, "size": "4K"},
        }
    )
    top, _ = top_of(tmp_path, platform)
    for fragment in (
        "i_jtag_tck => DBG_TCK",
        "o_jtag_tdo => DBG_TDO",
        "o_trc_data => TRC_DATA",
        "trace_te_index => TRACE_ENCODER_INDEX",
        "trace_funnel_index => TRACE_FUNNEL_INDEX",
        "soc_trace_funnel => true",
    ):
        check_in(fragment, top)
    check_not_in("trace_ram_index", top)


@pytest.mark.parametrize(
    ("parameters", "names", "rules"),
    [
        ({}, [], []),
        ({"DBG_TRACE": "True"}, ["TRACE_ENCODER", "TRACE_RAM"], []),
        ({"DBG_TRACE": "True"}, ["TRACE_ENCODER"], ["V-D1"]),
        (
            {"DBG_TRACE": "True", "DBG_TRACE_SINK": "PIB"},
            ["TRACE_ENCODER", "TRACE_PIB", "TRACE_FUNNEL"],
            [],
        ),
        (
            {"DBG_TRACE": "True", "DBG_TRACE_SINK": "ATB"},
            ["TRACE_ENCODER", "TRACE_ATB", "TRACE_RAM"],
            [],
        ),
        ({}, ["TRACE_ENCODER"], ["V-D2"]),
    ],
)
def test_the_windows_follow_the_parameters(
    parameters: dict[str, str], names: list[str], rules: list[str]
) -> None:
    """Cada componente tem a janela dele, e só ele."""
    platform: dict[str, Any] = {
        "core_parameters": parameters,
        "peripherals": [{"name": n} | _WINDOW for n in names],
    }
    found = [p.detail for p in trace_windows.problems(platform)]
    check_equal([text.split()[0] for text in found], rules)


def test_a_small_window_is_refused() -> None:
    """Um bloco de registradores tem 4 KiB."""
    platform = {
        "core_parameters": {"DBG_TRACE": "True"},
        "peripherals": [
            {"name": "TRACE_ENCODER", "base": 0, "size": "1K"},
            {"name": "TRACE_RAM"} | _WINDOW,
        ],
    }
    found = [p.detail for p in trace_windows.problems(platform)]
    check_equal([text.split()[0] for text in found], ["V-D3"])


def test_the_virtual_jtag_is_in_the_top(tmp_path: Path) -> None:
    """Com `VIRTUAL` o topo instancia a primitiva e a leva ao `soc`."""
    platform = yaml.safe_load(platform_file("de0-cv").read_text("utf-8"))
    platform["core"].setdefault("parameters", {})["DBG_JTAG"] = "VIRTUAL"
    platform["core"]["parameters"]["DBG_MODULE"] = True
    platform["core"]["extensions"].append("Sdext")
    top, _ = top_of(tmp_path, platform)
    check_in("debug_vjtag : entity work.virtual_jtag", top)
    check_in("instance_index => 4", top)
    check_in("i_debug_ir_in => debug_ir_in", top)


def test_the_top_ties_the_nmi_off(tmp_path: Path) -> None:
    """Sem papel de NMI na placa, o topo liga `i_nmi` a '0'."""
    platform = yaml.safe_load(platform_file("de0-cv").read_text("utf-8"))
    top, _ = top_of(tmp_path, platform)
    check_in("i_nmi => '0'", top)


@pytest.mark.parametrize("width", [2, 4])
def test_the_generator_refuses_ntrst_with_a_wide_trace(
    tmp_path: Path, width: int
) -> None:
    """A V35 vale já na geração, e não só no `check-memory-map`."""
    platform = yaml.safe_load(platform_file("de0-cv").read_text("utf-8"))
    platform["core"]["parameters"] = {
        "DBG_JTAG": "PINS",
        "DBG_TRACE": True,
        "DBG_TRACE_SINK": "PIB",
        "DBG_TRACE_PIB_WIDTH": width,
        "DBG_TRACE_CONNECTOR": "MIPI20",
    }
    platform["debug_pins"] = _PINS
    with pytest.raises(InputError, match="nTRST shares pin 16"):
        top_of(tmp_path, platform)
