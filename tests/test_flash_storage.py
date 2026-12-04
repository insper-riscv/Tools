"""Tests of the storage of a FLASH at any address."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import platform_file, top_of
from support import check_equal, check_in, check_not_in

from riscv_tools.memory_map.flash_storage import flash_storage
from riscv_tools.top_generator.offsets import offset

KIB = 1 << 10


@pytest.mark.parametrize(
    ("base", "size", "origin", "storage"),
    [
        # Logo depois da BOOT_MEMORY: do endereço zero, como sempre.
        (0x1000, 124 * KIB, 0, 128 * KIB),
        (0x1000, 64 * KIB, 0, 128 * KIB),
        # Num endereço alto o armazenamento é só o da FLASH.
        (0x10000000, 124 * KIB, 0x10000000, 128 * KIB),
        (0x00100000, 64 * KIB, 0x00100000, 64 * KIB),
        # Fora do múltiplo, no máximo o dobro.
        (0x00030000, 124 * KIB, 0x00020000, 256 * KIB),
        (0x0FFFF000, 8 * KIB, 0x0FFFE000, 16 * KIB),
    ],
)
def test_the_storage_follows_the_size_of_the_flash(
    base: int, size: int, origin: int, storage: int
) -> None:
    """The storage never grows with the address of the FLASH."""
    found = flash_storage(base, size)
    check_equal((found.origin, found.size), (origin, storage))


def test_only_the_bits_the_chip_checks_are_taken_out() -> None:
    """An origin that is a multiple of 64 MiB needs no logic."""
    check_equal(flash_storage(0x10000000, 124 * KIB).chip_offset, 0)
    check_equal(flash_storage(0x10000000, 124 * KIB).index_offset, 0)
    check_equal(flash_storage(0x00100000, 64 * KIB).chip_offset, 0x00100000)
    check_equal(flash_storage(0x00030000, 124 * KIB).index_offset, 0x20000)


def test_an_offset_of_zero_writes_nothing() -> None:
    """The default address keeps the text of the top."""
    kept = offset("fl_addr", "fl_chip_addr", 0)
    check_equal((kept.name, kept.body), ("fl_addr", ""))
    check_equal(len(kept.signals), 0)


def _top(tmp_path: Path, base: int, ctrl: bool = True) -> str:
    """Generate the DE0-CV top with the FLASH at `base`."""
    platform: dict[str, Any] = yaml.safe_load(
        platform_file("de0-cv").read_text("utf-8")
    )
    platform["memory"]["instructions"][0]["base"] = base
    if not ctrl:
        del platform["peripherals"]["FLASH_CTRL"]
        irq: dict[str, Any] = platform["interrupts"]
        sources: list[dict[str, Any]] = irq["sources"]
        irq["sources"] = [s for s in sources if s["name"] != "FLASH"]
    return top_of(tmp_path, platform)[0]


def test_the_top_takes_the_origin_out_of_the_addresses(
    tmp_path: Path,
) -> None:
    """The chip and the commands get addresses inside the storage."""
    top = _top(tmp_path, 0x00100000)
    check_in(
        "fl_chip_addr <= std_logic_vector(unsigned(fl_addr) - "
        'unsigned\'(x"00100000"));',
        top,
    )
    check_in("i_addr => fl_chip_addr", top)
    check_in("i_cmd_addr => fcmd_chip_addr", top)
    check_in('base_addr => x"00100000"', top)


def test_a_flash_at_a_multiple_of_64_mib_reads_without_logic(
    tmp_path: Path,
) -> None:
    """Only the commands see the origin at 0x10000000."""
    top = _top(tmp_path, 0x10000000)
    check_not_in("fl_chip_addr", top)
    check_in('base_addr => x"10000000"', top)


def test_the_default_address_keeps_the_top(tmp_path: Path) -> None:
    """Nothing is taken out after the BOOT_MEMORY."""
    top = _top(tmp_path, 0x1000)
    check_not_in("chip_addr", top)
    check_in("base_addr => (others => '0')", top)
