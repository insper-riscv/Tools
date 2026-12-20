"""certify.board: as partes que não precisam de placa."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from certify_support import fake_sdram
from support import build_elf, check_equal, check_in

from riscv_tools import flash_image, rom_writer
from riscv_tools.certify import board, flash
from riscv_tools.certify.symbols import elf_symbol
from riscv_tools.jtag import JtagLink

SDRAM_BASE = 0x40000000


def test_flash_stub_words() -> None:
    """Palavras do stub da FLASH."""
    fence_i, lui_t0, jr_t0 = flash.flash_stub_words(SDRAM_BASE)
    check_equal(fence_i, 0x0000100F)
    check_equal(lui_t0, 0x400002B7)  # lui t0, 0x40000
    check_equal(jr_t0, 0x00028067)  # jalr x0, 0(t0)


def test_flash_stub_rejects_an_unaligned_base() -> None:
    """O stub da FLASH rejeita uma base desalinhada."""
    with pytest.raises(ValueError):
        flash.flash_stub_words(SDRAM_BASE + 8)


def test_elf_symbol(tmp_path: Path) -> None:
    """Símbolo do ELF."""
    elf = tmp_path / "t.elf"
    symbols = {"tohost": 0x400FFFE0, "main": 0x40000010}
    elf.write_bytes(build_elf([(SDRAM_BASE, bytes(8))], symbols))
    check_equal(elf_symbol(elf, "tohost"), 0x400FFFE0)
    check_equal(elf_symbol(elf, "main"), 0x40000010)
    with pytest.raises(KeyError):
        elf_symbol(elf, "absent")


def test_image_words_stop_before_tohost(tmp_path: Path) -> None:
    """As palavras da imagem param antes do tohost."""
    code = bytes(range(8))
    htif = b"\xff" * 8
    elf = tmp_path / "t.elf"
    segments = [(SDRAM_BASE, code), (SDRAM_BASE + 0x20, htif)]
    elf.write_bytes(build_elf(segments, {"tohost": SDRAM_BASE + 0x20}))
    # o segmento HTIF começa em tohost e fica fora da imagem
    check_equal(flash.image_words(elf, SDRAM_BASE), [0x03020100, 0x07060504])


def test_display_follows_each_elf(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Com board_display, o display mostra AC e o número do ELF."""
    writes: list[int] = []
    verdicts: Iterator[bool | None] = iter([True, False, None])

    def write_display(_link: object, value: int) -> None:
        writes.append(value)

    def write_flash_stub(*_a: object, **_k: object) -> None:
        return None

    def run_elf(*_a: object, **_k: object) -> tuple[bool | None, int, float]:
        return (next(verdicts), 4, 0.1)

    def target_name(_cfg: object) -> str:
        return "t"

    def discover_elfs(directory: Path) -> list[Path]:
        return sorted(directory.glob("*.elf"))

    flags: list[bool] = []

    def write_fail(_link: object, failed: bool) -> bool:
        flags.append(failed)
        return failed

    monkeypatch.setattr(board.display, "write_display", write_display)
    monkeypatch.setattr(board.display, "write_fail", write_fail)
    monkeypatch.setattr(board, "write_flash_stub", write_flash_stub)
    monkeypatch.setattr(board, "run_elf", run_elf)
    elfs = tmp_path / "work" / "t" / "elfs"
    elfs.mkdir(parents=True)
    for name in ("a", "b", "c"):
        (elfs / f"{name}.elf").write_bytes(b"")
    monkeypatch.setattr(board.certify_core, "target_name", target_name)
    monkeypatch.setattr(board.certify_core, "discover_elfs", discover_elfs)
    cfg: dict[str, Any] = {
        "act": {
            "sdram_base": "0x40000000",
            "target_config": "x",
            "vendor_dir": ".",
            "extensions": "I",
            "jobs": 1,
            "board_display": True,
        }
    }
    result = board.run_suite_on_board(
        cfg, tmp_path, tmp_path / "b", cast(JtagLink, None), build=False
    )
    check_equal(result, {"a": True, "b": False, "c": None})
    check_equal(writes, [0xAC0001, 0xAC0002, 0xAC0003])
    # limpa no início, depois ligada pelo ELF que falhou e pelo que
    # estourou o tempo
    check_equal(flags, [False, True, True])


def test_flash_stub_sits_at_rom_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O stub da FLASH fica na base da ROM."""
    written: list[Path] = []

    def write_rom(_link: object, _cfg: object, mif: Path, *_a: object) -> bool:
        written.append(mif)
        return False

    monkeypatch.setattr(rom_writer, "write_rom_configured", write_rom)
    cfg = {
        "memory": {"instr_base": 0x800, "instr_words": 4},
        "quartus": {"instr_mem_instances": ["instr"]},
    }
    flash.write_flash_stub(cast(JtagLink, None), cfg, tmp_path, SDRAM_BASE)
    lines = written[0].read_text().splitlines()
    data = {
        int(a, 16): int(v, 16)
        for a, v in (
            ln.strip().rstrip(";").split(":")
            for ln in lines
            if ":" in ln and "[" not in ln
        )
    }
    first = flash.flash_stub_words(SDRAM_BASE)[0]
    check_equal(data[0x800 // 4], first)
    check_equal(data.get(0, 0), 0)


def _written_as(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, method: str
) -> list[str]:
    """Roda um ELF da FLASH numa placa falsa e lista o que foi feito."""
    calls: list[str] = []

    def write_rom(_link: object, cfg: dict[str, Any], *_a: object) -> bool:
        calls.append(f"write:{cfg['quartus']['instr_write_method']}")
        return cfg["quartus"]["instr_write_method"] == "jtag_loader"

    def pulse(_link: object, _cfg: object) -> None:
        calls.append("pulse")

    monkeypatch.setattr(rom_writer, "write_rom_configured", write_rom)
    monkeypatch.setattr(board.htif, "pulse_fromhost_configured", pulse)

    fake_sdram(monkeypatch)
    elf = tmp_path / "t.elf"
    segments = [(0x1000, bytes(8)), (SDRAM_BASE + 0x20, b"\xff" * 8)]
    elf.write_bytes(build_elf(segments, {"tohost": SDRAM_BASE + 0x20}))
    cfg: dict[str, Any] = {
        "quartus": {"instr_write_method": method},
        "act": {"flash_base": "0x1000", "flash_words": 16},
    }
    region = board.SdramRegion(SDRAM_BASE, 16, 1.0)
    board.run_elf_flash(
        cast(JtagLink, None),
        cfg,
        elf,
        region,
        board.BoardRun(tmp_path, False),
    )
    return calls


def test_run_elf_flash_follows_the_write_method(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """O editor de memória exige o pulso de fromhost e o loader não."""
    check_equal(
        _written_as(monkeypatch, tmp_path, "mem_edit"),
        ["write:mem_edit", "pulse"],
    )
    check_equal(
        _written_as(monkeypatch, tmp_path, "jtag_loader"),
        ["write:jtag_loader"],
    )


def test_bank_stub_words_jump_to_the_entry() -> None:
    """O payload do banco é lui t0 e jalr x0 para a entrada."""
    check_equal(flash.bank_stub_words(0x1200), [0x000012B7, 0x20028067])
    # parte baixa com o bit de sinal ligado gera carry na parte alta
    check_equal(flash.bank_stub_words(0x1800), [0x000022B7, 0x80028067])


def test_bank_image_wraps_the_code_in_a_valid_bank() -> None:
    """A imagem começa no banco, com o código na entrada."""
    cfg = {
        "instr_banks": {
            "banks": [{"name": "A", "base": 0x1000, "size": 0x1F000}]
        }
    }
    image, base = flash.bank_image(cfg, b"\xaa" * 8, 0x1200)
    check_equal(base, 0x1000)
    check_equal(len(image), 0x200 + 8)
    check_equal(image[0x200:], b"\xaa" * 8)
    header = flash_image.parse_header(image[:0x100])
    check_equal(header.size, 8)
    check_equal(
        image[0x100:0x108],
        b"".join(
            w.to_bytes(4, "little") for w in flash.bank_stub_words(0x1200)
        ),
    )


def test_bank_image_rejects_an_entry_inside_the_header() -> None:
    """Uma entrada antes do fim do payload é um erro."""
    cfg = {
        "instr_banks": {
            "banks": [{"name": "A", "base": 0x1000, "size": 0x1F000}]
        }
    }
    with pytest.raises(ValueError):
        flash.bank_image(cfg, b"\0" * 4, 0x1100)
    with pytest.raises(ValueError):
        flash.bank_image(cfg, b"\0" * 4, 0x1200, "Z")
    with pytest.raises(ValueError):
        flash.bank_image({}, b"\0" * 4, 0x1200)


def test_flash_code_of_a_bank_starts_at_the_storage_origin(
    tmp_path: Path,
) -> None:
    """O banco fica no seu endereço no armazenamento endereçado cru."""
    elf = tmp_path / "t.elf"
    code = bytes(range(16))
    segments = [(0x1200, code), (SDRAM_BASE + 0x20, b"\xff" * 8)]
    elf.write_bytes(build_elf(segments, {"tohost": SDRAM_BASE + 0x20}))
    cfg: dict[str, Any] = {
        "act": {"flash_bank": "A", "flash_entry": "0x1200"},
        "memory": {"instr_origin": 0},
        "instr_banks": {
            "banks": [{"name": "A", "base": 0x1000, "size": 0x1F000}]
        },
    }
    image = board.flash_code(cfg, elf, SDRAM_BASE)
    check_equal(len(image), 0x1200 + 16)
    check_equal(image[0x1200:], code)
    check_equal(image[:0x1000], bytes(0x1000))


def test_an_elf_over_the_flash_fails_and_the_suite_goes_on(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Código que não cabe na FLASH é relatado, sem exceção."""

    def write_rom(*_a: object) -> bool:
        return True

    monkeypatch.setattr(rom_writer, "write_rom_configured", write_rom)
    fake_sdram(monkeypatch)
    elfs: list[Path] = []
    for name, size in (("big", 128), ("small", 8)):
        elf = tmp_path / f"{name}.elf"
        segments = [(0x1000, bytes(size)), (SDRAM_BASE + 0x20, bytes(8))]
        elf.write_bytes(build_elf(segments, {"tohost": SDRAM_BASE + 0x20}))
        elfs.append(elf)

    def find_elfs(*_a: object, **_k: object) -> list[Path]:
        return elfs

    monkeypatch.setattr(board, "find_elfs", find_elfs)
    cfg: dict[str, Any] = {
        "quartus": {},
        "act": {
            "sdram_base": "0x40000000",
            "flash_base": "0x1000",
            "flash_words": 16,
        },
    }
    result = board.run_suite_on_board(
        cfg, tmp_path, tmp_path / "b", cast(JtagLink, None)
    )
    check_equal(result, {"big": False, "small": True})
    out = capsys.readouterr().out
    check_in("big: FAIL (not run:", out)
    check_in("small: PASS", out)


def test_flash_stub_counts_from_the_storage_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Com `instr_origin`, o stub não é preenchido até o endereço."""
    written: list[Path] = []

    def write_rom(_link: object, _cfg: object, mif: Path, *_a: object) -> bool:
        written.append(mif)
        return False

    monkeypatch.setattr(rom_writer, "write_rom_configured", write_rom)
    cfg = {
        "memory": {
            "instr_base": 0x100000,
            "instr_origin": 0x100000,
            "instr_words": 4,
        }
    }
    flash.write_flash_stub(cast(JtagLink, None), cfg, tmp_path, SDRAM_BASE)
    check_in("DEPTH=4;", written[0].read_text())
