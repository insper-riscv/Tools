"""certify.board: o ELF precisa caber na região zerada da SDRAM."""

from pathlib import Path
from typing import Any, cast

import pytest
from support import build_elf, check_equal, check_in

from riscv_tools.certify import board, flash
from riscv_tools.jtag import JtagLink

SDRAM_BASE = 0x40000000
TOHOST = SDRAM_BASE + 0x20


def _elf(
    tmp_path: Path, segments: list[tuple[int, bytes]], tohost: int = TOHOST
) -> Path:
    """Write an ELF with the segments and a tohost symbol."""
    elf = tmp_path / "t.elf"
    elf.write_bytes(build_elf(segments, {"tohost": tohost}))
    return elf


def test_data_after_tohost_is_loaded_and_tohost_is_cleared(
    tmp_path: Path,
) -> None:
    """A segment past the HTIF words stays in the image."""
    elf = _elf(
        tmp_path,
        [
            (SDRAM_BASE, b"\x01" * 4),
            (TOHOST, b"\xff" * 8),
            (TOHOST + 8, b"\x02" * 4),
        ],
    )
    words = flash.image_words(elf, SDRAM_BASE)
    check_equal(len(words), 11)
    check_equal(words[8:], [0, 0, 0x02020202])


@pytest.mark.parametrize(
    ("segments", "tohost"),
    [
        ([(SDRAM_BASE, bytes(68))], TOHOST),
        ([(SDRAM_BASE + 0x100, b"\x01")], TOHOST),
        ([(SDRAM_BASE, bytes(4))], SDRAM_BASE + 64),
        ([(SDRAM_BASE, bytes(4))], SDRAM_BASE - 8),
    ],
    ids=["too-long", "far-segment", "tohost-after", "tohost-before"],
)
def test_an_elf_outside_the_region_is_not_run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    segments: list[tuple[int, bytes]],
    tohost: int,
) -> None:
    """The board is not touched and the ELF fails."""
    touched: list[str] = []

    def touch(*_a: object) -> None:
        touched.append("sdram")

    def done(*_a: object) -> list[int]:
        return [1]

    monkeypatch.setattr(board.sdram_debug, "fill", touch)
    monkeypatch.setattr(board.sdram_debug, "load_words", touch)
    monkeypatch.setattr(board.sdram_debug, "read_words", done)
    monkeypatch.setattr(board.htif, "pulse_fromhost_configured", touch)
    monkeypatch.setattr(board, "write_flash_stub", touch)
    elf = _elf(tmp_path, segments, tohost)

    def find_elfs(*_a: object, **_k: object) -> list[Path]:
        return [elf]

    monkeypatch.setattr(board, "find_elfs", find_elfs)
    cfg: dict[str, Any] = {
        "act": {"sdram_base": "0x40000000", "sdram_region_bytes": 64}
    }
    result = board.run_suite_on_board(
        cfg, tmp_path, tmp_path / "b", cast(JtagLink, None)
    )
    check_equal(result, {"t": False})
    check_equal(touched, [])
    check_in("t: FAIL (not run:", capsys.readouterr().out)
