"""certify: as imagens que a simulação carrega de um ELF do ACT4."""

from pathlib import Path

import pytest
from support import build_elf, check_equal

from riscv_tools.certify import images

SDRAM_BASE = 0x40000000


def test_sdram_boot_words_jump_to_the_base() -> None:
    """As palavras de boot da SDRAM saltam para a base."""
    nop, lui_x1, jalr_x0 = images.sdram_boot_words(SDRAM_BASE)
    check_equal(nop, 0x00000013)
    check_equal(lui_x1, 0x400000B7)  # lui x1, 0x40000
    check_equal(jalr_x0, 0x00008067)  # jalr x0, 0(x1)


def test_sdram_boot_words_reject_an_unaligned_base() -> None:
    """As palavras de boot da SDRAM rejeitam base desalinhada."""
    with pytest.raises(ValueError):
        images.sdram_boot_words(SDRAM_BASE + 4)


def test_write_sdram_images_joins_the_segments_from_the_base(
    tmp_path: Path,
) -> None:
    """A escrita das imagens da SDRAM une os segmentos pela base."""
    code = bytes(range(16))
    data = b"\xaa\xbb\xcc\xdd"
    elf = tmp_path / "t.elf"
    elf.write_bytes(build_elf([(SDRAM_BASE, code), (SDRAM_BASE + 0x20, data)]))
    paths = images.write_sdram_images(elf, tmp_path, "t", SDRAM_BASE)
    check_equal(set(paths), {"boot_hex_path", "sdram_hex_path", "hex_path"})
    words = paths["sdram_hex_path"].read_text().lower().split()
    check_equal(len(words), 9)  # 0x24 bytes, com o vão preenchido de zeros
    check_equal(words[0], "03020100")
    check_equal(words[4:8], ["00000000"] * 4)
    check_equal(words[8], "ddccbbaa")
    boot = paths["boot_hex_path"].read_text().lower().split()
    check_equal(boot, ["00000013", "400000b7", "00008067"])
    check_equal(paths["hex_path"], paths["boot_hex_path"])


def test_write_flash_images_split_the_flash_from_the_sdram(
    tmp_path: Path,
) -> None:
    """A escrita das imagens da FLASH separa o código dos dados."""
    flash_base = 0x20000000
    code = bytes(range(8))
    data = b"\xaa\xbb\xcc\xdd"
    elf = tmp_path / "t.elf"
    elf.write_bytes(build_elf([(flash_base, code), (SDRAM_BASE, data)]))
    paths = images.write_flash_images(
        elf, tmp_path, "t", flash_base, SDRAM_BASE
    )
    check_equal(set(paths), {"boot_hex_path", "hex_path", "sdram_hex_path"})
    check_equal(
        paths["hex_path"].read_text().lower().split(),
        [
            "03020100",
            "07060504",
        ],
    )
    check_equal(
        paths["sdram_hex_path"].read_text().lower().split(), ["ddccbbaa"]
    )
    # a boot memory salta para a FLASH: lui x1, 0x20000
    boot = paths["boot_hex_path"].read_text().lower().split()
    check_equal(boot, ["00000013", "200000b7", "00008067"])
