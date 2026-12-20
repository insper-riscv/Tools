"""Testes de chip_package."""

from pathlib import Path
from typing import Any

import pytest
from multifpga_support import CHIPS
from support import check_equal, check_in, check_not_in

from riscv_tools.board_inputs import InputError, chip_view
from riscv_tools.board_schema import Catalog
from riscv_tools.chip_package import (
    chip_io_delays,
    package_name,
    render_chip_package,
)


def load_chip(chips: Path, name: str) -> dict[str, Any]:
    """Lê um chip do catálogo como os geradores o veem."""
    return chip_view(Catalog(chips, chips).load_chip(name))


def test_the_package_name_is_a_vhdl_identifier() -> None:
    """Hifens viram sublinhados e as letras ficam minúsculas."""
    check_equal(package_name("IS42S16320D-7"), "chip_is42s16320d_7_pkg")


def test_the_timings_are_those_of_the_handwritten_package() -> None:
    """Os nomes e valores são os do sdram_pkg.vhd atual."""
    text = render_chip_package(load_chip(CHIPS, "IS42S16320D-7"))
    for line in (
        "constant T_CK_PS : natural := 7000;",
        "constant T_RCD_PS : natural := 15000;",
        "constant T_RP_PS : natural := 15000;",
        "constant T_RAS_PS : natural := 42000;",
        "constant T_RC_PS : natural := 60000;",
        "constant T_RFC_PS : natural := 63000;",
        "constant T_WR_PS : natural := 14000;",
        "constant T_MRD_CK : natural := 2;",
        "constant T_INIT_PS : natural := 200_000_000;",
        "constant T_REFI_PS : natural := 7_812_500;",
        "constant INIT_REFRESHES : natural := 8;",
        "constant CAS_LATENCY : natural := 3;",
    ):
        check_in(line, " ".join(text.split()).replace("  ", " "))
    check_in('"0000000110001"', text)
    check_in("package chip_is42s16320d_7_pkg is", text)


def test_the_mode_register_follows_the_burst() -> None:
    """Com 32 bits (2 chips) o burst é 1 e muda o registrador."""
    chip = load_chip(CHIPS, "IS42S16320B-7")
    check_in('"0000000110000"', render_chip_package(chip, 1))
    check_in('"0000000110010"', render_chip_package(chip, 4))


def test_the_organization_gives_the_widths() -> None:
    """Os bits de linha, coluna e banco vêm da organização."""
    text = render_chip_package(load_chip(CHIPS, "AS4C4M16SA-7BCN"))
    check_in("ROW_BITS : natural := 12;", " ".join(text.split()))
    check_in("COL_BITS : natural := 8;", " ".join(text.split()))
    check_in("BANK_BITS : natural := 2;", " ".join(text.split()))


def test_a_nor_chip_has_no_sdram_constants() -> None:
    """O pacote NOR traz os seus tempos e não o registrador de modo."""
    text = render_chip_package(load_chip(CHIPS, "S29GL064N90"))
    check_in("ACCESS_NS", text)
    check_in("PAGE_ACCESS_NS", text)
    check_in("SECTOR_BYTES : natural := 65536", " ".join(text.split()))
    check_not_in("MODE_REG", text)


def test_an_sdram_without_a_timing_is_refused() -> None:
    """A falta de tRCD falha com o nome do chip."""
    chip = load_chip(CHIPS, "IS42S16320D-7")
    del chip["timing"]["trcd_ps"]
    with pytest.raises(InputError, match="trcd_ps"):
        render_chip_package(chip)


def test_the_io_delays_are_those_of_the_handwritten_sdc() -> None:
    """Saída de 1,5 e -0,8 ns, entrada de 5,4 e 2,5 ns."""
    delays = chip_io_delays(load_chip(CHIPS, "IS42S16320D-7"))
    check_equal(
        (
            delays.output_max_ns,
            delays.output_min_ns,
            delays.input_max_ns,
            delays.input_min_ns,
        ),
        (1.5, -0.8, 5.4, 2.5),
    )
