"""Testes do armazenamento de uma FLASH em qualquer endereço."""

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
    """O armazenamento não cresce com o endereço da FLASH."""
    found = flash_storage(base, size)
    check_equal((found.origin, found.size), (origin, storage))


def test_only_the_bits_the_chip_checks_are_taken_out() -> None:
    """Uma origem múltipla de 64 MiB não precisa de lógica."""
    check_equal(flash_storage(0x10000000, 124 * KIB).chip_offset, 0)
    check_equal(flash_storage(0x10000000, 124 * KIB).index_offset, 0)
    check_equal(flash_storage(0x00100000, 64 * KIB).chip_offset, 0x00100000)
    check_equal(flash_storage(0x00030000, 124 * KIB).index_offset, 0x20000)


def test_an_offset_of_zero_writes_nothing() -> None:
    """O endereço padrão mantém o texto do topo."""
    kept = offset("fl_addr", "fl_chip_addr", 0)
    check_equal((kept.name, kept.body), ("fl_addr", ""))
    check_equal(len(kept.signals), 0)


def _top(tmp_path: Path, size: str, ctrl: bool = True) -> str:
    """Gera o topo da DE0-CV com uma FLASH de `size` após o boot."""
    platform: dict[str, Any] = yaml.safe_load(
        platform_file("de0-cv").read_text("utf-8")
    )
    platform["memory"]["instructions"][0]["size"] = size
    if not ctrl:
        del platform["peripherals"]["FLASH_CTRL"]
        irq: dict[str, Any] = platform["interrupts"]
        sources: list[dict[str, Any]] = irq["sources"]
        irq["sources"] = [s for s in sources if s["name"] != "INSTR"]
    return top_of(tmp_path, platform)[0]


def test_the_top_takes_the_origin_out_of_the_addresses(
    tmp_path: Path,
) -> None:
    """O chip e os comandos recebem endereços do armazenamento."""
    top = _top(tmp_path, "4K")
    check_in(
        "fl_chip_addr <= std_logic_vector(unsigned(fl_addr) - "
        'unsigned\'(x"00001000"));',
        top,
    )
    check_in("i_addr => fl_chip_addr", top)
    check_in("i_cmd_addr => fcmd_chip_addr", top)
    check_in('base_addr => x"00001000"', top)


def test_the_default_address_keeps_the_top(tmp_path: Path) -> None:
    """Nada é subtraído se o armazenamento começa em zero."""
    top = _top(tmp_path, "252K")
    check_not_in("chip_addr", top)
    check_in("base_addr => (others => '0')", top)
