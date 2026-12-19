"""certify.board: o gravador de instruções parte de --root."""

from pathlib import Path
from typing import Any, cast

import pytest
from certify_support import fake_sdram
from support import build_elf, check_equal

from riscv_tools import rom_writer
from riscv_tools.certify import board
from riscv_tools.jtag import JtagLink

SDRAM_BASE = 0x40000000


@pytest.mark.parametrize(
    "act",
    [{}, {"flash_base": "0x1000", "flash_words": 16}],
    ids=["stub", "flash"],
)
def test_the_project_root_reaches_the_instruction_writer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, act: dict[str, Any]
) -> None:
    """nor_program finds its programmer under the root, not the CWD."""
    roots: list[object] = []

    def write_rom(
        _link: object, _cfg: object, _mif: Path, *extra: object
    ) -> bool:
        roots.extend(extra or [None])
        return True

    monkeypatch.setattr(rom_writer, "write_rom_configured", write_rom)
    fake_sdram(monkeypatch)
    elf = tmp_path / "t.elf"
    segments = [(0x1000, bytes(8)), (SDRAM_BASE, bytes(8))]
    elf.write_bytes(build_elf(segments, {"tohost": SDRAM_BASE + 0x20}))

    def find_elfs(*_a: object, **_k: object) -> list[Path]:
        return [elf]

    monkeypatch.setattr(board, "find_elfs", find_elfs)
    cfg: dict[str, Any] = {
        "memory": {"instr_base": 0, "instr_words": 4},
        "quartus": {},
        "act": {"sdram_base": "0x40000000", "sdram_region_bytes": 64, **act},
    }
    root = tmp_path / "project"
    board.run_suite_on_board(cfg, root, tmp_path / "b", cast(JtagLink, None))
    check_equal(roots, [root])
