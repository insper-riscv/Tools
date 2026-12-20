"""Pinos de depuração e trace: conectores da placa e `debug_pins`."""

import itertools
import re
from pathlib import Path
from typing import Any

import pytest
from catalog_support import fresh_board, fresh_platform, pin, write_catalog
from support import check, check_equal, check_in

from riscv_tools.board_check import check_platform
from riscv_tools.board_check.catalog_check import check_catalog
from riscv_tools.board_schema import (
    Catalog,
    SchemaError,
    parse_board,
    parse_debug_pins,
)

_HEADERS = ["GPIO_0[9:0]", "GPIO_1[9:0]"]
_HSMC = "HSMC_D[19:0],HSMC_CLKIN_N[1:1]"
_MIPI20 = {"DBG_TRACE": "True", "DBG_TRACE_CONNECTOR": "MIPI20"}
_JTAG = {
    "tck": "GPIO_0[0]",
    "tms": "GPIO_0[1]",
    "tdi": "GPIO_0[2]",
    "tdo": "GPIO_0[3]",
}


def _signal(
    name: str, number: str, direction: str = "inout", level: str = "3.3 V"
) -> dict[str, str]:
    """Faz um sinal do arquivo de pinos da placa de teste."""
    return pin(name, number) | {"direction": direction, "io_standard": level}


def _catalog(
    root: Path,
    extra: list[dict[str, str]] | None = None,
    connectors: dict[str, Any] | None = None,
) -> None:
    """Grava uma placa com dois cabeçalhos e um conector rápido."""
    board = fresh_board()
    board["io"]["gpio"] = {"signals": _HEADERS, "bidirectional": True}
    del board["io"]["display"]
    del board["memories"]["nor"]
    del board["console"]["uart"]
    board["connectors"] = connectors or {
        "MIPI20": _HEADERS,
        "MICTOR38": _HSMC,
    }
    pins = [_signal("CLK", "M9", "in"), _signal("RST", "P22", "in")]
    pins += [_signal("DRAM_CLK", "A1", "out")]
    pins += [_signal(f"LED[{i}]", f"L{i}", "out") for i in range(10)]
    pins += [
        _signal(f"GPIO_{header}[{i}]", f"G{header}_{i}")
        for header in range(2)
        for i in range(10)
    ]
    pins += [
        _signal(f"HSMC_D[{i}]", f"H{i}", level="2.5 V") for i in range(20)
    ]
    pins += [_signal("HSMC_CLKIN_N1", "H30", "in", "2.5 V")]
    write_catalog(root, board=board, pins=pins + (extra or []))


def _trace(width: int, header: str = "GPIO_0") -> dict[str, str]:
    """Dá os pinos de trace de um cabeçalho, depois dos do JTAG."""
    return {
        "clk": f"{header}[9]",
        "data": f"{header}[{width + 3}:4]",
    }


def _platform(
    debug_pins: dict[str, Any] | None, **parameters: str
) -> dict[str, Any]:
    """Dá a plataforma base com pinos de depuração e parâmetros."""
    found = fresh_platform()
    if debug_pins is not None:
        found["debug_pins"] = debug_pins
    found["core_parameters"] = parameters
    return found


def _findings(root: Path, platform: dict[str, Any]) -> list[str]:
    """Dá os achados das regras dos pinos de depuração."""
    return [
        f"{item.rule} {item.text}"
        for item in check_platform(platform, root)
        if item.rule in ("V30", "V31", "V32", "V33", "V34", "V35")
    ]


def _expected(
    root: Path, platform: dict[str, Any], rule: str, text: str
) -> None:
    """Confere que um achado da regra tem o texto."""
    found = _findings(root, platform)
    check(any(f.startswith(rule) and text in f for f in found), str(found))


def _pib(width: int, connector: str, **more: str) -> dict[str, str]:
    """Dá os parâmetros de um trace pelos pinos."""
    return {
        "DBG_TRACE": "True",
        "DBG_TRACE_SINK": "PIB",
        "DBG_TRACE_PIB_WIDTH": str(width),
        "DBG_TRACE_CONNECTOR": connector,
    } | more


@pytest.mark.parametrize(
    ("width", "connector", "jtag"),
    list(
        itertools.product(
            (1, 2, 4), ("NONE", "MIPI20"), ("NONE", "PINS", "VIRTUAL")
        )
    ),
)
def test_every_width_fits_the_small_connector(
    tmp_path: Path, width: int, connector: str, jtag: str
) -> None:
    """Larguras 1 a 4, com e sem o conector, e cada JTAG."""
    _catalog(tmp_path)
    pins: dict[str, Any] = {"trace": _trace(width)}
    if jtag == "PINS":
        pins["jtag"] = _JTAG
    platform = _platform(pins, **_pib(width, connector, DBG_JTAG=jtag))
    check_equal(_findings(tmp_path, platform), [])


@pytest.mark.parametrize("width", [1, 2, 4, 8, 16])
def test_every_width_fits_the_high_speed_connector(
    tmp_path: Path, width: int
) -> None:
    """O JTAG pode ficar fora do cabeçalho do `MICTOR38`."""
    _catalog(tmp_path)
    trace = {"clk": "HSMC_D[19]", "data": f"HSMC_D[{width - 1}:0]"}
    platform = _platform(
        {"trace": trace, "jtag": _JTAG},
        **_pib(width, "MICTOR38", DBG_JTAG="PINS"),
    )
    check_equal(_findings(tmp_path, platform), [])


@pytest.mark.parametrize(
    ("connector", "data", "jtag"),
    [
        ("NONE", "GPIO_0[4]", {}),
        ("MIPI20", "GPIO_0[4]", _JTAG),
        ("MIPI20", "GPIO_0[4]", _JTAG | {"trst_n": "GPIO_0[8]"}),
        ("MICTOR38", "HSMC_D[0]", {}),
    ],
)
def test_the_serial_mode_takes_one_pin_and_no_clock(
    tmp_path: Path, connector: str, data: str, jtag: dict[str, str]
) -> None:
    """Largura 0 é o modo serial do `PIB`, sem achado de V30 a V35."""
    _catalog(tmp_path)
    pins: dict[str, Any] = {"trace": {"data": data}}
    asked = _pib(0, connector)
    if jtag:
        pins["jtag"] = jtag
        asked["DBG_JTAG"] = "PINS"
    check_equal(_findings(tmp_path, _platform(pins, **asked)), [])


@pytest.mark.parametrize(
    ("trace", "message"),
    [
        (
            {"data": "GPIO_0[4]", "clk": "GPIO_0[9]"},
            "not used with the serial",
        ),
        ({"data": "GPIO_0[5:4]"}, "which takes 1"),
        ({}, "needs debug_pins.trace.data"),
    ],
)
def test_wrong_pins_of_the_serial_mode(
    tmp_path: Path, trace: dict[str, str], message: str
) -> None:
    """Sem relógio e com um só pino de dados."""
    _catalog(tmp_path)
    platform = _platform({"trace": trace}, **_pib(0, "NONE"))
    _expected(tmp_path, platform, "V31", message)


def test_a_platform_without_debug_pins_has_no_findings(tmp_path: Path) -> None:
    """Sem pedido nada é conferido; o destino RAM não usa pinos."""
    _catalog(tmp_path)
    check_equal(_findings(tmp_path, _platform(None)), [])
    ram = _platform(None, DBG_TRACE="True", DBG_JTAG="VIRTUAL")
    check_equal(_findings(tmp_path, ram), [])


def test_a_connector_the_board_lacks_is_refused(tmp_path: Path) -> None:
    """A placa sem `connectors` não recebe adaptadora."""
    write_catalog(tmp_path)
    platform = _platform(None, DBG_TRACE_CONNECTOR="MICTOR38")
    _expected(tmp_path, platform, "V30", "declares no header")


@pytest.mark.parametrize(
    ("pins", "parameters", "message"),
    [
        (None, {"DBG_JTAG": "PINS"}, "needs debug_pins.jtag.tdo"),
        (None, {"DBG_JTAG": "OTHER"}, "DBG_JTAG must be one of"),
        (None, _pib(2, "NONE"), "needs debug_pins.trace.clk"),
        ({"trace": _trace(2)}, _pib(4, "NONE"), "has 2 signal(s)"),
        ({"jtag": _JTAG}, {}, "only used with DBG_JTAG PINS"),
        ({"trace": _trace(1)}, {}, "only used with DBG_TRACE_SINK PIB"),
        ({"trace": {"aux": "GPIO_0[8]"}}, {}, "only used with DBG_TRACE_CONN"),
        ({"other": {}}, {}, "is not one of jtag, trace"),
        ({"jtag": {"nrst": "GPIO_0[0]"}}, {}, "is not one of tck"),
        ({"jtag": "GPIO_0[0]"}, {}, "must be a mapping"),
        ({"jtag": {"tck": "GPIO_0[1:0]"}}, {}, "from 1 to 1 signal(s)"),
    ],
)
def test_signals_that_do_not_match_the_parameters(
    tmp_path: Path,
    pins: dict[str, Any] | None,
    parameters: dict[str, str],
    message: str,
) -> None:
    """A V31 cobre o que falta, sobra ou está mal escrito."""
    _catalog(tmp_path)
    _expected(tmp_path, _platform(pins, **parameters), "V31", message)


@pytest.mark.parametrize(
    ("changed", "rule", "message"),
    [
        ({"tck": "NOPE"}, "V32", "has no signal 'NOPE'"),
        ({"tck": "LED[0]"}, "V32", "is in and the board signal LED[0] is out"),
        ({"tdo": "CLK"}, "V32", "is out and the board signal CLK is in"),
        ({"tms": "GPIO_0[0]"}, "V32", "already used by debug_pins.jtag.tck"),
        ({"tck": "CLK"}, "V33", "used by the reference clock"),
        ({"tms": "RST"}, "V33", "used by the reset"),
        ({"tdo": "LED[1]"}, "V33", "used by io.leds"),
        ({"tdo": "DRAM_CLK"}, "V33", "used by the sdram"),
    ],
)
def test_a_signal_that_cannot_be_wired_is_refused(
    tmp_path: Path, changed: dict[str, str], rule: str, message: str
) -> None:
    """A V32 é sobre o sinal; a V33, sobre quem mais usa o pino."""
    _catalog(tmp_path)
    platform = _platform({"jtag": _JTAG | changed}, DBG_JTAG="PINS")
    _expected(tmp_path, platform, rule, message)


@pytest.mark.parametrize("name", ["LED1", "LED[1]"])
def test_a_flat_pins_file_still_clashes(tmp_path: Path, name: str) -> None:
    """A placa diz `LED[9:0]` e o `pins.yaml` escreve `LED0`."""
    _catalog(tmp_path)
    path = tmp_path / "boards" / "bd" / "pins.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(r"LED\[(\d+)\]", r"LED\1", text), encoding="utf-8")
    platform = _platform({"jtag": _JTAG | {"tdo": name}}, DBG_JTAG="PINS")
    _expected(tmp_path, platform, "V33", "used by io.leds")


def test_two_spellings_of_one_pin_in_one_key_are_refused(
    tmp_path: Path,
) -> None:
    """Dois nomes de um pino na mesma chave são a V32."""
    _catalog(tmp_path)
    data = ["HSMC_CLKIN_N1", "HSMC_CLKIN_N[1]"]
    platform = _platform({"trace": {"data": data}}, **_pib(2, "NONE"))
    _expected(tmp_path, platform, "V32", "already used by debug_pins.trace")


@pytest.mark.parametrize(
    ("written", "asked"), [("EXT1", "EXT[1]"), ("EXT[1]", "EXT1")]
)
def test_an_inferred_pin_in_the_other_spelling_needs_the_flag(
    tmp_path: Path, written: str, asked: str
) -> None:
    """A V16 vale nas duas grafias do sinal."""
    extra = [_signal(written, "X1") | {"confirmed": "inferred"}]
    _catalog(tmp_path, extra)
    platform = _platform({"jtag": _JTAG | {"tck": asked}}, DBG_JTAG="PINS")
    refused = [
        item.text
        for item in check_platform(platform, tmp_path)
        if item.rule == "V16"
    ]
    check(any(written in text for text in refused), str(refused))


def test_a_gpio_block_keeps_its_pins(tmp_path: Path) -> None:
    """Um pino de um bloco de expansão não leva o JTAG."""
    _catalog(tmp_path)
    platform = _platform({"jtag": _JTAG}, DBG_JTAG="PINS")
    # A forma que a leitura do arquivo entrega: lista, com `roles`.
    block = {
        "name": "EXP",
        "kind": "gpio",
        "roles": ["gpio"],
        "base": 0x80008000,
        "groups": [[0, 1]],
    }
    platform["peripherals"] = [block]
    _expected(tmp_path, platform, "V33", "the GPIO block EXP")


@pytest.mark.parametrize(
    ("trace", "connector", "outside"),
    [
        (_trace(2) | {"clk": "GPIO_1[0]"}, "MIPI20", "GPIO_"),
        ({"clk": "GPIO_0[9]", "data": "HSMC_D[1:0]"}, "MICTOR38", "GPIO_0[9]"),
    ],
)
def test_the_connector_takes_one_header(
    tmp_path: Path, trace: dict[str, str], connector: str, outside: str
) -> None:
    """Sinais de dois cabeçalhos não chegam à mesma adaptadora."""
    _catalog(tmp_path)
    platform = _platform({"trace": trace}, **_pib(2, connector))
    _expected(tmp_path, platform, "V34", "outside it: " + outside)


def test_the_jtag_of_the_small_connector_is_on_its_header(
    tmp_path: Path,
) -> None:
    """O `MIPI20` leva o JTAG, que vai no mesmo cabeçalho."""
    _catalog(tmp_path)
    platform = _platform(
        {"trace": _trace(2, "GPIO_1"), "jtag": _JTAG},
        **_pib(2, "MIPI20", DBG_JTAG="PINS"),
    )
    _expected(tmp_path, platform, "V34", "outside it")


def test_one_reference_voltage_on_the_connector(tmp_path: Path) -> None:
    """A entrada de relógio dedicada segue outro jumper."""
    other = _signal("HSMC_CLKIN0", "H31", "in", "3.3 V")
    _catalog(tmp_path, [other], {"MIPI20": _HSMC + ",HSMC_CLKIN0"})
    jtag = {
        "tck": "HSMC_CLKIN0",
        "tms": "HSMC_D[1]",
        "tdi": "HSMC_D[2]",
        "tdo": "HSMC_D[3]",
    }
    platform = _platform({"jtag": jtag}, DBG_JTAG="PINS", **_MIPI20)
    _expected(tmp_path, platform, "V34", "one reference voltage")


@pytest.mark.parametrize(
    ("width", "jtag", "trace", "message"),
    [
        (2, {"trst_n": "GPIO_0[8]"}, {}, "nTRST shares pin 16"),
        (4, {}, {"aux": "GPIO_0[8]"}, "pins 18 and 20"),
    ],
)
def test_the_shared_pins_of_the_small_connector(
    tmp_path: Path,
    width: int,
    jtag: dict[str, str],
    trace: dict[str, str],
    message: str,
) -> None:
    """O nTRST e os sinais auxiliares tiram bits do trace."""
    _catalog(tmp_path)
    platform = _platform(
        {"trace": _trace(width) | trace, "jtag": _JTAG | jtag},
        **_pib(width, "MIPI20", DBG_JTAG="PINS"),
    )
    _expected(tmp_path, platform, "V35", message)


@pytest.mark.parametrize(
    ("width", "jtag", "trace"),
    [
        (1, {"trst_n": "GPIO_0[8]"}, {}),
        (2, {}, {"aux": ["GPIO_0[7]", "GPIO_0[8]"]}),
    ],
)
def test_the_shared_pins_within_the_width(
    tmp_path: Path, width: int, jtag: dict[str, str], trace: dict[str, Any]
) -> None:
    """Um bit com nTRST e dois com os sinais auxiliares."""
    _catalog(tmp_path)
    platform = _platform(
        {"trace": _trace(width) | trace, "jtag": _JTAG | jtag},
        **_pib(width, "MIPI20", DBG_JTAG="PINS"),
    )
    check_equal(_findings(tmp_path, platform), [])


def test_an_inferred_debug_pin_needs_the_flag(tmp_path: Path) -> None:
    """A regra V16 conta os pinos de depuração como usados."""
    extra = [_signal("EXT", "X1") | {"confirmed": "inferred"}]
    _catalog(tmp_path, extra)
    platform = _platform({"jtag": _JTAG | {"tck": "EXT"}}, DBG_JTAG="PINS")
    refused = [
        item.text
        for item in check_platform(platform, tmp_path)
        if item.rule == "V16"
    ]
    check(any("EXT" in text for text in refused), str(refused))


def test_a_connector_cites_signals_of_the_board(tmp_path: Path) -> None:
    """O `check-boards` recusa um sinal que a placa não tem."""
    _catalog(tmp_path)
    check_equal(check_catalog(Catalog.for_root(tmp_path)), [])
    path = tmp_path / "boards" / "bd" / "board.yaml"
    text = path.read_text(encoding="utf-8")
    renamed = text.replace("GPIO_1[9:0]", "GPIO_2[0:0]")
    path.write_text(renamed, encoding="utf-8")
    problems = check_catalog(Catalog.for_root(tmp_path))
    check(any("connectors.MIPI20" in text for text in problems), str(problems))


@pytest.mark.parametrize(
    ("connectors", "message"),
    [
        ({"MIPI10": "GPIO_0[9:0]"}, "is not a connector"),
        ({"MIPI20": []}, "must be a group of signals"),
    ],
)
def test_a_malformed_connector_is_refused(
    connectors: dict[str, Any], message: str
) -> None:
    """O esquema da placa nomeia os dois conectores."""
    board = fresh_board() | {"connectors": connectors}
    with pytest.raises(SchemaError) as refused:
        parse_board(board)
    check_in(message, str(refused.value))


def test_a_section_that_is_no_mapping_is_reported() -> None:
    """`debug_pins` escrito como lista."""
    signals, problems = parse_debug_pins({"debug_pins": []})
    check_equal(len(signals), 0)
    check_equal(problems, ["debug_pins must be a mapping"])


def test_a_block_without_io_keeps_its_pins(tmp_path: Path) -> None:
    """Um pino de um bloco de LEDs sem `io.leds` não leva o JTAG."""
    _catalog(tmp_path)
    platform = _platform({"jtag": _JTAG | {"tdo": "LED[1]"}}, DBG_JTAG="PINS")
    del platform["io"]["leds"]
    platform["peripherals"] = [
        {
            "name": "LEDS",
            "kind": "gpio",
            "roles": ["leds"],
            "base": 0x80008000,
            "groups": [[0, 1]],
        }
    ]
    _expected(tmp_path, platform, "V33", "the block LEDS")
