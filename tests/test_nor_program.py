"""nor_program: the map of the programmer and the image of a bank."""

from pathlib import Path
from typing import Any, cast

import pytest
from support import check_equal

from riscv_tools import bin_to_image, cli, nor_program
from riscv_tools.cli import board_cmd
from riscv_tools.nor_program import core

CFG = {
    "memory": {
        "data_base": 0x40000000,
        "data_words": 1 << 24,
        "tohost_addr": 0x43FFFFE8,
        "instr_base": 0x1000,
    }
}


def test_the_layout_keeps_the_job_below_the_image() -> None:
    """The job sits 32 bytes before the image, inside the RAM."""
    layout = nor_program.layout_of(CFG)
    check_equal(layout.image - layout.job, 32)
    check_equal(layout.ram_end, 0x44000000)
    check_equal(layout.program, 0x40100000)


def test_the_data_of_the_programmer_ends_at_the_stdout_buffer() -> None:
    """The linker may use the RAM up to the stdout buffer."""
    layout = nor_program.layout_of(CFG)
    check_equal(layout.data + layout.data_size, 0x43FFFBE0)


def test_the_bank_image_is_the_header_and_the_payload_in_whole_pages() -> None:
    """The size in the header gives the end; the page is 256 bytes."""
    words = [0] * 2048
    words[1024 : 1024 + 5] = [0x52564946, 300, 0, 1, 0]
    image = nor_program.load_bank_image(words, 0x1000)
    check_equal(len(image), 768)
    check_equal(image[:4], bytes.fromhex("46495652"))
    check_equal(image[256 + 300 :], b"\xff" * (768 - 556))


def test_an_image_without_header_page_is_refused() -> None:
    """A FLASH shorter than the header page has no image."""
    with pytest.raises(ValueError, match="header"):
        nor_program.load_bank_image([0] * 1025, 0x1000)


def test_the_words_of_a_block_are_padded_with_ff() -> None:
    """A block that ends in half a word is completed with 0xFF."""
    check_equal(
        core.words_of(b"\x01\x02\x03\x04\x05"), [0x04030201, 0xFFFFFF05]
    )


def _magic_reads(monkeypatch: pytest.MonkeyPatch, word: int) -> None:
    """Make every read of the RAM answer the same word."""

    def read(*_: object) -> list[int]:
        return [word]

    monkeypatch.setattr(core.ram_target, "read_words", read)


def test_a_taken_magic_returns_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The boot memory erased the magic, so the core is running."""
    _magic_reads(monkeypatch, 0)
    core.wait_until_taken(cast(Any, None), 0, 0, timeout_s=0)


def test_a_magic_that_stays_is_a_stuck_core(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A core that never restarts is reported in seconds."""
    _magic_reads(monkeypatch, core.RAM_BOOT_MAGIC)
    with pytest.raises(TimeoutError, match="did not start"):
        core.wait_until_taken(cast(Any, None), 0, 0, timeout_s=0)


def test_write_rom_finds_the_programmer_under_the_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--root` places the programmer, not the current folder."""
    seen: list[Path] = []

    def program_bank(
        _link: object, _cfg: object, programmer: Path, _job: object
    ) -> int:
        seen.append(programmer)
        return 1

    def image(*_args: object) -> bytes:
        return b""

    def link(_cfg: object) -> None:
        return None

    monkeypatch.setattr(nor_program, "program_bank", program_bank)
    monkeypatch.setattr(nor_program, "load_bank_image", image)
    monkeypatch.setattr(board_cmd, "jtag_link", link)
    (tmp_path / "config.yaml").write_text(
        "quartus: {instr_write_method: nor_program}\n"
        "paths: {build_dir: build}\n"
        "memory: {instr_base: 4096}\n"
    )
    (tmp_path / "p.bin").write_bytes(bytes(4))
    bin_to_image.bin_to_mif(tmp_path / "p.bin", tmp_path / "p.mif", depth=1)
    argv = ["riscv-tools", "--root", str(tmp_path)]
    argv += ["--config", str(tmp_path / "config.yaml")]
    argv += ["write-instr", str(tmp_path / "p.mif")]
    monkeypatch.setattr("sys.argv", argv)

    cli.main()

    programmer = tmp_path / "build/nor_programmer/nor_programmer.bin"
    check_equal(seen, [programmer])
