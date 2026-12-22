"""certify.board: o salto só entra depois do primeiro ELF na SDRAM."""

from pathlib import Path
from typing import Any, cast

import pytest
from certify_support import fake_sdram
from support import build_elf

from riscv_tools import rom_writer
from riscv_tools.certify import board
from riscv_tools.jtag import JtagLink

SDRAM_BASE = 0x40000000


def _fake_board(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Substitui a placa por uma lista do que foi feito nela."""
    calls: list[str] = []

    def write_rom(_link: object, cfg: dict[str, Any], *_a: object) -> bool:
        calls.append("stub")
        return cfg["quartus"]["instr_write_method"] == "jtag_loader"

    def pulse(_link: object, _cfg: object) -> None:
        calls.append("pulse")

    def load() -> None:
        calls.append("load")

    monkeypatch.setattr(rom_writer, "write_rom_configured", write_rom)
    monkeypatch.setattr(board.htif, "pulse_fromhost_configured", pulse)
    fake_sdram(monkeypatch, on_load=load)
    return calls


def _run_two_elfs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, method: str
) -> list[str]:
    """Executa dois ELFs a partir da SDRAM e lista o que foi feito."""
    calls = _fake_board(monkeypatch)
    elfs: list[Path] = []
    for name in ("a", "b"):
        elf = tmp_path / f"{name}.elf"
        symbols = {"tohost": SDRAM_BASE + 0x20}
        elf.write_bytes(build_elf([(SDRAM_BASE, bytes(8))], symbols))
        elfs.append(elf)

    def find_elfs(*_a: object, **_k: object) -> list[Path]:
        return elfs

    monkeypatch.setattr(board, "find_elfs", find_elfs)
    cfg: dict[str, Any] = {
        "memory": {"instr_base": 0, "instr_words": 4},
        "quartus": {"instr_write_method": method},
        "act": {"sdram_base": "0x40000000", "sdram_region_bytes": 64},
    }
    board.run_suite_on_board(
        cfg, tmp_path, tmp_path / "b", cast(JtagLink, None)
    )
    return calls


def test_the_loader_releases_the_core_on_a_loaded_sdram(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """O stub vem após a primeira carga e substitui o pulso dela."""
    assert _run_two_elfs(monkeypatch, tmp_path, "jtag_loader") == [
        "load",
        "stub",
        "load",
        "pulse",
    ]


def test_the_memory_editor_pulses_after_the_stub(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """O editor não reinicia o núcleo, então o fromhost o faz."""
    assert _run_two_elfs(monkeypatch, tmp_path, "mem_edit") == [
        "load",
        "stub",
        "pulse",
        "load",
        "pulse",
    ]
