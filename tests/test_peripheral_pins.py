"""Testes de `pins`, os sinais que a plataforma dá a um periférico."""

from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import workspace_of
from peripherals_support import request
from support import check, check_equal, check_in, check_not_in

from riscv_tools.app_api.describe import describe
from riscv_tools.board_check import check_platform_file
from riscv_tools.board_generate import GenerateRequest, generate
from riscv_tools.board_inputs import InputError
from riscv_tools.board_schema import Catalog, pin_uses
from riscv_tools.memory_map import external, load_platform
from riscv_tools.pin_assignments.core import PinError

_ON_GPIO = {
    "rx": "GPIO[0]",
    "tx": "GPIO[1]",
    "cts": "GPIO[2]",
    "rts": "GPIO[3]",
}


def _prepare(
    tmp_path: Path, pins: dict[str, Any] | None, **extra: Any
) -> GenerateRequest:
    """Dá o exemplo de UART com `pins` e outros periféricos."""
    found = request(tmp_path, "uart")
    text = found.platform_file.read_text(encoding="utf-8")
    document = cast("dict[str, Any]", yaml.safe_load(text))
    peripherals = document["peripherals"]
    if pins is not None:
        peripherals["SERIAL"]["pins"] = pins
    peripherals.update(extra)
    dumped = yaml.safe_dump(document, sort_keys=False)
    found.platform_file.write_text(dumped, encoding="utf-8")
    return found


def _top(found: GenerateRequest) -> tuple[str, str]:
    """Gera e dá o topo e as atribuições de pinos."""
    files = generate(found).files
    top = next(t for n, t in files.items() if n.endswith("_top.vhd"))
    qsf = next(t for n, t in files.items() if n.endswith(".qsf"))
    return " ".join(top.split()), qsf


def _findings(tmp_path: Path, found: GenerateRequest) -> list[str]:
    """Dá os achados das regras sobre `pins`."""
    return [
        f"{item.rule} {item}"
        for item in check_platform_file(found.platform_file, tmp_path)
        if item.rule in ("V26", "V27", "V28")
    ]


def test_the_chosen_signals_reach_the_top_and_the_qsf(
    tmp_path: Path,
) -> None:
    """A UART no conector de expansão, e não no conector dela."""
    text, qsf = _top(_prepare(tmp_path, _ON_GPIO))
    check_in("i_uart_rx => GPIO_0", text)
    check_in("o_uart_tx => GPIO_1", text)
    check_in("i_uart_cts => GPIO_2", text)
    check_in("o_uart_rts => GPIO_3", text)
    check_in("set_location_assignment PIN_AB22 -to GPIO_0", qsf)
    check_in("set_location_assignment PIN_AC15 -to GPIO_1", qsf)
    check_not_in("SER_TXD", text)


def test_a_pin_not_written_keeps_the_one_of_the_board(
    tmp_path: Path,
) -> None:
    """Só o `tx` muda de lugar."""
    text, _ = _top(_prepare(tmp_path, {"tx": "GPIO[1]"}))
    check_in("o_uart_tx => GPIO_1", text)
    check_in("i_uart_rx => SER_RXD", text)


def test_a_board_without_the_bus_serves_a_peripheral_with_pins(
    tmp_path: Path,
) -> None:
    """Uma segunda UART não copia a placa e vive de `pins`."""
    second = {
        "kind": "uart",
        "base": 0x80230000,
        "pins": {"rx": "GPIO[4]", "tx": "GPIO[5]"},
    }
    found = _prepare(tmp_path, None, SERIAL2=second)
    text, _ = _top(found)
    check_in("i_uart_rx => GPIO_4", text)
    check_in("i_uart_cts => '0'", text)
    loaded = load_platform(found.platform_file)
    check_equal(external.instances(loaded), {"SERIAL": 0, "SERIAL2": 1})


def test_a_wide_pin_takes_a_list_of_signals(tmp_path: Path) -> None:
    """As quatro linhas de dados do cartão SD, de sinais separados."""
    card = {
        "kind": "sd_spi",
        "base": 0x80008000,
        "pins": {
            "clk": "GPIO[4]",
            "cmd": "GPIO[5]",
            "dat": [f"GPIO[{i}]" for i in (6, 7, 9, 8)],
        },
    }
    text, qsf = _top(_prepare(tmp_path, None, CARD=card))
    check_in("CARD_dat_pins : inout std_logic_vector(3 downto 0)", text)
    check_in("set_location_assignment PIN_AE16 -to CARD_dat_pins[1]", qsf)


@pytest.mark.parametrize(
    ("pins", "message"),
    [
        ({"tx": "NOPE"}, "pins.yaml has no signal 'NOPE'"),
        ({"tx": "KEY[1]"}, "pin tx is out and the board signal KEY[1] is in"),
        (
            {"rx": "LEDR[0]"},
            "pin rx is in and the board signal LEDR[0] is out",
        ),
        ({"tx": "GPIO[1:0]"}, "pin tx has 1 bit(s) and 2 signal(s)"),
        ({"rx": "GPIO[1]", "tx": "GPIO[1]"}, "GPIO[1] is chosen twice"),
    ],
)
def test_signals_that_cannot_be_wired_are_refused(
    tmp_path: Path, pins: dict[str, str], message: str
) -> None:
    """A geração e a regra dão a mesma mensagem."""
    found = _prepare(tmp_path, pins)
    with pytest.raises(InputError) as refused:
        generate(found)
    check_in(message, str(refused.value))
    check(any(message in text for text in _findings(tmp_path, found)))


def test_a_bidirectional_pin_needs_a_bidirectional_signal(
    tmp_path: Path,
) -> None:
    """As linhas I2C não cabem numa saída."""
    bus = {
        "kind": "i2c",
        "base": 0x80008000,
        "pins": {"scl": "LEDR[0]", "sda": "GPIO[5]"},
    }
    with pytest.raises(InputError) as refused:
        generate(_prepare(tmp_path, None, BUS=bus))
    check_in("pin scl is inout", str(refused.value))


def test_a_missing_required_pin_is_refused(tmp_path: Path) -> None:
    """Sem cópia da placa, `pins` cita todo pino de que precisa."""
    second = {"kind": "uart", "base": 0x80230000, "pins": {"rx": "GPIO[4]"}}
    with pytest.raises(InputError) as refused:
        generate(_prepare(tmp_path, None, SERIAL2=second))
    check_in("the pins ['tx'] have no signal", str(refused.value))


@pytest.mark.parametrize(
    ("signal", "owner"),
    [("KEY[0]", "the reset"), ("SW[3]", "")],
)
def test_a_pin_of_the_board_is_refused_or_warned(
    tmp_path: Path, signal: str, owner: str
) -> None:
    """Pino em uso é erro. O de um componente sem uso gera aviso."""
    found = _findings(tmp_path, _prepare(tmp_path, {"rx": signal}))
    if owner:
        check(any(t.startswith("V27") and owner in t for t in found))
    else:
        check(any(t.startswith("V28 W") and "switches" in t for t in found))


def test_a_flat_reset_signal_is_still_refused(tmp_path: Path) -> None:
    """A placa diz `KEY[0]` e o arquivo de pinos escreve `KEY0`."""
    found = _prepare(tmp_path, {"rx": "KEY0"})
    path = tmp_path / "boards" / "example" / "pins.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("KEY[0]", "KEY0"), encoding="utf-8")
    refused = [t for t in _findings(tmp_path, found) if t.startswith("V27")]
    check(any("the reset" in t for t in refused), str(refused))


def test_two_peripherals_on_one_pin_are_refused(tmp_path: Path) -> None:
    """Um sinal em dois periféricos cai na regra dos compartilhados."""
    second = {
        "kind": "uart",
        "base": 0x80230000,
        "pins": {"rx": "GPIO[0]", "tx": "GPIO[5]"},
    }
    found = _prepare(tmp_path, _ON_GPIO, SERIAL2=second)
    refused = [
        str(item)
        for item in check_platform_file(found.platform_file, tmp_path)
        if item.rule == "V25"
    ]
    check(any("GPIO[0]" in text and "SERIAL2" in text for text in refused))
    with pytest.raises(PinError, match="assigned to both"):
        generate(found)


def test_a_gpio_block_keeps_its_pins(tmp_path: Path) -> None:
    """Um pino num grupo de bloco de expansão não pode ser escolhido."""
    block = {
        "kind": "gpio",
        "role": "gpio",
        "base": 0x80002000,
        "groups": [[0, 1]],
    }
    found = _prepare(tmp_path, _ON_GPIO, EXP=block)
    board = tmp_path / "boards" / "example" / "board.yaml"
    text = board.read_text(encoding="utf-8")
    board.write_text(
        text.replace(
            "io:\n",
            'io:\n  gpio: {signals: "GPIO[35:0]", bidirectional: true}\n',
        ),
        encoding="utf-8",
    )
    refused = [t for t in _findings(tmp_path, found) if t.startswith("V27")]
    check(any("the GPIO block EXP" in t for t in refused))
    catalog = Catalog.for_root(tmp_path)
    loaded = catalog.load_board("example")
    uses = pin_uses(loaded, catalog.load_pins("example", loaded))
    check_equal((uses["GPIO[2]"].free, uses["GPIO[2]"].index), (True, 2))
    check_equal(uses["SW[0]"].component, "switches")
    check_equal(uses["SER_TXD"].component, "serial")
    check_equal(uses["DRAM_CLK"].component, "sdram")


@pytest.mark.parametrize(
    "pins",
    ["GPIO[0]", {"nope": "GPIO[0]"}, {"tx": 3}, {"tx": []}],
)
def test_a_malformed_pins_field_is_refused(tmp_path: Path, pins: Any) -> None:
    """A plataforma não carrega."""
    found = _prepare(tmp_path, pins)
    with pytest.raises(ValueError, match=r"peripherals\.SERIAL\.pins"):
        load_platform(found.platform_file)


def test_describe_gives_the_pins_of_each_kind(tmp_path: Path) -> None:
    """O app aprende direção, necessidade e largura da base."""
    data = describe(workspace_of(tmp_path), "workspace", None).data
    check_equal(data["limits"]["peripheral_pins"], True)
    listed = cast("list[dict[str, Any]]", data["peripheral_kinds"])
    kinds = {item["kind"]: item for item in listed}
    check_in("buses", data["boards"][0])
    serial = {p["name"]: p for p in kinds["uart"]["pins"][""]}
    check_equal(
        (serial["rx"]["direction"], serial["tx"]["direction"]), ("in", "out")
    )
    check_equal(serial["cts"]["when"], "opt_flow_control")
    check_equal(serial["cts"]["required"], False)
    check_equal(kinds["sd_spi"]["pins"][""][2]["width"], 4)
    check_equal(
        sorted(kinds["adc"]["pins"]), ["adc128s022", "ltc2308", "max10"]
    )
    check_equal(kinds["video"]["pins"], {})


def test_a_pin_of_a_block_without_io_is_refused(tmp_path: Path) -> None:
    """O bloco traz o papel dele, mesmo sem o `io` listá-lo."""
    block = {
        "kind": "gpio",
        "roles": ["switches"],
        "base": 0x80008000,
        "groups": [[0, 1, 2, 3]],
    }
    found = _findings(
        tmp_path, _prepare(tmp_path, {"rx": "SW[3]"}, SWITCHES=block)
    )
    check(any(t.startswith("V27") and "SWITCHES" in t for t in found))
