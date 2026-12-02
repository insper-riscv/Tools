"""Testes do que um projeto novo tira do catálogo de placas."""

from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import CHIP, vga
from support import check_equal, check_in, check_not_in

from riscv_tools.board_schema import Board, Catalog, parse_board
from riscv_tools.new_project.board_defaults import (
    KIB,
    board_defaults,
    sdram_bytes,
)
from riscv_tools.new_project.naming import snake
from riscv_tools.new_project.offered import (
    block_text,
    check_offered,
    offered,
    parse_peripherals,
)

BOARDS = Path(__file__).parent / "fixtures" / "boards"


def _catalog(tmp_path: Path) -> Catalog:
    """Monta um catálogo com as placas de teste e um chip de SDRAM."""
    for name in ("IS42S16320D-7", "IS42S16160B-7", "IS42S16320B-7"):
        (tmp_path / f"{name}.yaml").write_text(
            yaml.safe_dump({**CHIP, "chip": name})
        )
    return Catalog(BOARDS, tmp_path)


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


def test_the_sdram_is_the_ram_when_the_clock_phase_is_known(
    tmp_path: Path,
) -> None:
    """A DE0-CV usa a SDRAM inteira e a FLASH emulada grande."""
    catalog = _catalog(tmp_path)
    found = board_defaults(_board("de0-cv"), catalog)
    check_equal(
        (found.ram_kind, found.flash_bytes, found.ram_bytes),
        ("sdram", 124 * KIB, 64 * KIB * KIB),
    )


def test_a_small_board_with_sdram_keeps_a_small_flash(
    tmp_path: Path,
) -> None:
    """A DE0-Nano tem poucos blocos de RAM."""
    found = board_defaults(_board("de0-nano"), _catalog(tmp_path))
    check_equal((found.ram_kind, found.flash_bytes), ("sdram", 28 * KIB))


@pytest.mark.parametrize(
    ("name", "flash", "ram"),
    [("de10-nano", 124, 64), ("mkr-vidor-4000", 12, 8)],
)
def test_without_a_usable_sdram_both_memories_are_emulated(
    name: str, flash: int, ram: int, tmp_path: Path
) -> None:
    """Sem SDRAM no FPGA, ou sem a fase do relógio dela, emula tudo."""
    catalog = _catalog(tmp_path)
    check_equal(sdram_bytes(_board(name), catalog), 0)
    found = board_defaults(_board(name), catalog)
    check_equal(
        (found.ram_kind, found.flash_bytes, found.ram_bytes),
        ("emulated", flash * KIB, ram * KIB),
    )


def test_the_peripherals_follow_the_board() -> None:
    """Os nomes oferecidos vêm dos papéis de E/S e de `buses`."""
    names = offered(_board("de0-cv"))
    for name in ("uart", "clint", "plic", "ledr", "kbd", "mouse", "sd"):
        check_in(name, names)
    check_in("video", names)
    check_not_in("i2c", names)
    mkr = offered(_board("mkr-vidor-4000"))
    check_not_in("ledr", mkr)
    check_in("serial", mkr)


def test_the_pins_of_a_bus_set_its_fields() -> None:
    """Chip do ADC, três fios do acelerômetro e cópias do papel."""
    nano = offered(_board("de0-nano"))
    check_in("chip: adc128s022", nano["adc"].fields)
    check_in("three_wire: true", nano["accel"].fields)
    de2 = offered(_board("de2-115"))
    check_in("device: mouse", de2["mouse"].fields)
    check_equal(de2["i2c1"].key, "I2C1")


def test_the_block_is_written_in_the_order_asked() -> None:
    """A ordem dos blocos é a dos índices."""
    board = _board("de0-cv")
    text = block_text(("uart", "ledr"), board)
    check_equal(list(yaml.safe_load(text)["peripherals"]), ["UART", "LEDR"])
    check_equal(block_text((), board), "peripherals: {}\n")


def test_a_peripheral_the_board_lacks_is_refused() -> None:
    """A mensagem diz o que a placa oferece."""
    with pytest.raises(ValueError, match="it offers: uart"):
        check_offered(("lcd",), _board("de0-cv"))
    with pytest.raises(ValueError, match="listed twice"):
        parse_peripherals("uart,UART")


def test_snake() -> None:
    """Hifens viram sublinhados no VHDL."""
    check_equal(snake("de0-cv"), "de0_cv")
