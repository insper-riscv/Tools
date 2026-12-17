"""Testes do que um projeto novo tira do catálogo de placas."""

from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import vga, write_platform_data
from support import check_equal, check_in, check_not_in

from riscv_tools.board_schema import Board, parse_board
from riscv_tools.new_project.naming import snake
from riscv_tools.new_project.offered import (
    Offer,
    block_text,
    check_offered,
    json_block,
    offered,
    parse_peripherals,
)
from riscv_tools.new_project.target_data import (
    Target,
    load_board_defaults,
    load_target,
)

BOARDS = Path(__file__).parent / "fixtures" / "boards"


# Os papéis de `buses` que os testes põem nas placas de teste, que não
# os declaram.
BUSES: dict[str, dict[str, Any]] = {
    "de0-cv": {
        "ps2": [
            {"clk": "PS2_CLK", "dat": "PS2_DAT"},
            {"clk": "PS2_CLK2", "dat": "PS2_DAT2"},
        ],
        "sd": {"clk": "SD_CLK", "cmd": "SD_CMD", "dat": "SD_DATA[3:0]"},
    },
    "de0-nano": {
        "adc": {
            "chip": "adc128s022",
            "cs_n": "ADC_CS_N",
            "sclk": "ADC_SCLK",
            "saddr": "ADC_SADDR",
            "sdat": "ADC_SDAT",
        },
        "adxl345": {
            "cs_n": "G_SENSOR_CS_N",
            "sclk": "I2C_SCLK",
            "mosi": "I2C_SDAT",
        },
    },
    "de2-115": {
        "ps2": [
            {"clk": "PS2_CLK", "dat": "PS2_DAT"},
            {"clk": "PS2_CLK2", "dat": "PS2_DAT2"},
        ],
        "i2c": [
            {"scl": "EEP_I2C_SCLK", "sda": "EEP_I2C_SDAT"},
            {"scl": "I2C_SCLK", "sda": "I2C_SDAT"},
        ],
    },
    "mkr-vidor-4000": {"serial": {"rx": "bMKR_D[13]", "tx": "bMKR_D[14]"}},
}


def _board(name: str) -> Board:
    """Lê uma placa de teste, com os `buses` e a fase da SDRAM."""
    data = cast(
        "dict[str, Any]",
        yaml.safe_load((BOARDS / name / "board.yaml").read_text()),
    )
    data["buses"] = BUSES.get(name, {})
    if name == "de0-cv":
        data["io"]["video"] = vga()
    if name == "de0-nano":
        data["memories"]["sdram"]["clk_phase_ps"] = 7000
    return parse_board(data, name)


def _target(tmp_path: Path) -> Target:
    """Lê o alvo de placa de uma `Platform` de teste."""
    write_platform_data(tmp_path, "de0-cv")
    return load_target(tmp_path, "fpga")


def test_the_memories_come_from_the_board_file(tmp_path: Path) -> None:
    """Tamanhos e tipos são os do `defaults.yaml` da placa."""
    write_platform_data(tmp_path, "de0-cv")
    found = load_board_defaults(tmp_path / ".", "de0-cv")
    check_equal(
        (found.instr_bytes, found.ram_kind, found.data_bytes),
        (124 * 1024, "sdram", 64 * 1024 * 1024),
    )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (None, "has no such file"),
        ("[1]", "not a YAML mapping"),
        ("memory: {instructions: {type: emulated}}", "data must be"),
        (
            "memory:\n  instructions: {type: sdram, size: 4K}\n"
            "  data: {type: sdram, size: 4K}\n",
            "emulated instruction memory",
        ),
    ],
)
def test_a_bad_board_file_names_the_problem(
    tmp_path: Path, text: str | None, message: str
) -> None:
    """A mensagem diz o arquivo e o campo."""
    if text is not None:
        folder = tmp_path / "boards" / "x"
        folder.mkdir(parents=True)
        (folder / "defaults.yaml").write_text(text)
    with pytest.raises(ValueError, match=message):
        load_board_defaults(tmp_path, "x")


def test_the_peripherals_follow_the_board(tmp_path: Path) -> None:
    """Os nomes oferecidos vêm dos papéis de E/S e de `buses`."""
    target = _target(tmp_path)
    names = offered(_board("de0-cv"), target)
    for name in ("uart", "clint", "plic", "leds", "kbd", "mouse", "sd"):
        check_in(name, names)
    check_in("video", names)
    check_not_in("i2c", names)
    check_equal(names["kbd"].signals, ("PS2_CLK", "PS2_DAT"))
    check_equal(names["leds"].signals, ("LEDR[9:0]",))
    mkr = offered(_board("mkr-vidor-4000"), target)
    check_not_in("leds", mkr)
    check_in("serial", mkr)


def test_the_pins_of_a_bus_set_its_fields(tmp_path: Path) -> None:
    """Chip do ADC, três fios do acelerômetro e cópias do papel."""
    target = _target(tmp_path)
    nano = offered(_board("de0-nano"), target)
    check_equal(nano["adc"].block["chip"], "adc128s022")
    check_equal(nano["accel"].block["three_wire"], True)
    de2 = offered(_board("de2-115"), target)
    check_equal(de2["mouse"].block["device"], "mouse")
    check_equal(de2["i2c1"].key, "I2C1")
    check_equal(json_block(de2["mouse"].block)["base"], "0x80007100")


def test_the_block_is_written_in_the_order_asked(tmp_path: Path) -> None:
    """A ordem dos blocos é a dos índices."""
    offers = offered(_board("de0-cv"), _target(tmp_path))
    groups = Offer("GPIO", {"kind": "gpio", "groups": [[0, 1], [2]]})
    text = block_text(("uart", "gpio", "leds"), {**offers, "gpio": groups})
    data = yaml.safe_load(text)["peripherals"]
    check_equal(list(data), ["UART", "GPIO", "LEDS"])
    check_equal(data["GPIO"]["groups"], [[0, 1], [2]])
    check_equal(data["LEDS"]["groups"], "solo")
    check_in("base: 0xC0000000", text)
    check_equal(block_text((), offers), "peripherals: {}\n")


def test_a_peripheral_the_board_lacks_is_refused(tmp_path: Path) -> None:
    """A mensagem diz o que a placa oferece."""
    offers = offered(_board("de0-cv"), _target(tmp_path))
    with pytest.raises(ValueError, match="it offers: uart"):
        check_offered(("lcd",), offers, "board de0-cv")
    with pytest.raises(ValueError, match="listed twice"):
        parse_peripherals("uart,UART")


def test_snake() -> None:
    """Hifens viram sublinhados no VHDL."""
    check_equal(snake("de0-cv"), "de0_cv")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("ledr", "leds"),
        ("sw", "switches"),
        ("key", "keys"),
        ("hex", "display"),
    ],
)
def test_an_earlier_peripheral_name_says_the_new_one(
    old: str, new: str
) -> None:
    """A renamed name of `--peripherals` is refused with the new one."""
    with pytest.raises(ValueError, match=f"{old!r} is called {new!r}"):
        check_offered((old,), {}, "board de0-cv")
