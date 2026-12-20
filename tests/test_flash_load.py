"""Testes do lado do host para a FLASH na SDRAM."""

import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from support import build_elf, check, check_equal, check_in

from riscv_tools import (
    flash_image,
    flash_load,
    ram_dump,
    ram_load,
    ram_target,
    ram_zero,
    rom_writer,
    sdram_debug,
)
from riscv_tools.jtag import JtagLink
from riscv_tools.ram_target import SdramDebugRam
from riscv_tools.sdram_debug import core as sdram_core
from riscv_tools.sdram_debug import stream as sdram_stream
from riscv_tools.sdram_windows import Window

LINK = JtagLink(hardware_name="cable", device_name="device")
INSTR = Window("INSTR", 0x1000, 0x1FFF000, 0x1000)
DATA = Window("DATA", 0x40000000, 0x2000000, 0x2000000)
BURST = 32


@dataclass
class Board:
    """Representa a placa e responde aos dois scripts como o hardware.

    A palavra de capacidades, o nível do hold, o CRC e o burst seguem
    o contrato de `sdram_debug.md`.
    """

    info: int = 0x30000 | (BURST << 8)
    memory: dict[int, int] = field(default_factory=dict[int, int])
    hold: bool = False
    holds: list[bool] = field(default_factory=list[bool])
    bursts: list[int] = field(default_factory=list[int])
    crc_fault: bool = False
    calls: list[tuple[Any, ...]] = field(default_factory=list[tuple[Any, ...]])

    def run(self, _link: JtagLink, script: str, *args: Any) -> Any:
        """Registra a chamada e a responde."""
        self.calls.append((script, *args))
        stdout = getattr(self, f"_{args[0]}")(*args[1:])
        return type("Completed", (), {"stdout": stdout})()

    def _info(self) -> str:
        return f"INFO={self.info:08x}"

    def _hold(self, value: int) -> str:
        self.hold = bool(value)
        self.holds.append(self.hold)
        return "OK"

    def _crc(self, first: int, count: int) -> str:
        if self.crc_fault:
            return "CRC=00000000"
        data = b"".join(
            struct.pack("<I", self.memory.get(first + i, 0))
            for i in range(count)
        )
        return f"CRC={zlib.crc32(data):08x}"

    def _streamwrite(self, first: int, path: Path) -> str:
        check(self.hold, "the FLASH is written with the core held")
        self.bursts.append(first)
        words = [int(t, 16) for t in Path(path).read_text("utf-8").split()]
        check(len(words) % BURST == 0, "a burst is whole")
        self.memory |= {first + i: w for i, w in enumerate(words)}
        return f"OK {len(words)}"

    def _streamread(self, first: int, count: int, path: Path) -> str:
        words = [self.memory.get(first + i, 0) for i in range(count)]
        Path(path).write_text("".join(f"{w:08x}\n" for w in words), "utf-8")
        return f"OK {count}"

    def _load(self, first: int, path: Path) -> str:
        words = [int(t, 16) for t in Path(path).read_text("utf-8").split()]
        self.memory |= {first + i: w for i, w in enumerate(words)}
        return f"OK {len(words)}"

    def _read(self, first: int, count: int) -> str:
        words = (self.memory.get(first + i, 0) for i in range(count))
        return "WORDS=" + " ".join(str(w) for w in words)

    def _write(self, first: int, value: int, _be: int = 0xF) -> str:
        self.memory[first] = value
        return "OK"

    def _fill(self, first: int, count: int, value: int) -> str:
        self.memory |= {first + i: value for i in range(count)}
        return "OK"


@pytest.fixture(name="board")
def _board_fixture(monkeypatch: pytest.MonkeyPatch) -> Board:
    """Substitui os scripts do quartus pelo modelo da placa."""
    model = Board()
    monkeypatch.setattr(sdram_core, "run_tcl", model.run)
    monkeypatch.setattr(sdram_stream, "run_tcl", model.run)
    return model


def _image(size: int) -> bytes:
    """Fornece uma imagem empacotada com o payload do tamanho pedido."""
    return flash_image.pack(bytes(range(256)) * (size // 256), 7)


def test_the_capability_word_tells_what_the_bitstream_has() -> None:
    """Os bits 15:8 são o burst, o bit 16 o hold e o bit 17 o CRC."""
    caps = sdram_debug.decode_capabilities(0x00030000 | (32 << 8))
    check_equal((caps.stream_words, caps.hold, caps.crc), (32, True, True))
    check(caps.can_load_flash)
    none = sdram_debug.decode_capabilities(0)
    check_equal((none.stream_words, none.hold, none.crc), (0, False, False))
    check(not none.can_load_flash)


def test_the_flash_is_written_by_burst_and_checked_by_the_crc(
    board: Board,
) -> None:
    """A imagem chega à janela e depois o núcleo é liberado."""
    image = _image(4096)
    crc = flash_load.load_flash(
        LINK, INSTR, flash_load.FlashImage(0x1000, image, 256)
    )
    check_equal(crc, zlib.crc32(image))
    words = len(image) // 4
    stored = [board.memory[0x1000 // 4 + i] for i in range(words)]
    check_equal(struct.pack(f"<{words}I", *stored), image)
    check_equal(board.holds, [True, False])
    check_equal(board.hold, False)


def test_the_header_of_a_bank_is_written_last(board: Board) -> None:
    """Uma escrita interrompida deixa um banco que o BOOT não valida."""
    image = _image(4096)
    flash_load.load_flash(
        LINK, INSTR, flash_load.FlashImage(0x1000, image, 256)
    )
    check_equal(board.bursts, [0x1000 // 4 + 64, 0x1000 // 4])


def test_a_tail_that_is_not_a_burst_goes_word_by_word(board: Board) -> None:
    """A escrita nunca passa do fim da imagem."""
    data = bytes(range(200))
    flash_load.load_flash(LINK, INSTR, flash_load.FlashImage(0x1000, data))
    check_equal(len([c for c in board.calls if c[1] == "streamwrite"]), 1)
    check_equal(board.memory.get(0x1000 // 4 + 50), None)
    loads = [c[:3] for c in board.calls if c[1] == "load"]
    check_equal(loads, [("sdram_dbg.tcl", "load", 0x1000 // 4 + 32)])


def test_a_bitstream_without_hold_is_refused(board: Board) -> None:
    """A FLASH nunca é escrita enquanto o núcleo pode rodar."""
    board.info = (BURST << 8) | 0x20000
    with pytest.raises(flash_load.FlashLoadError, match="no hold and CRC"):
        flash_load.load_flash(
            LINK, INSTR, flash_load.FlashImage(0x1000, b"\0" * 16)
        )
    check_equal(board.holds, [])
    check_equal(board.memory, {})


def test_a_crc_that_differs_is_an_error_and_the_core_is_released(
    board: Board,
) -> None:
    """O BOOT valida os bancos e escolhe o que está íntegro."""
    board.crc_fault = True
    with pytest.raises(flash_load.FlashLoadError, match="CRC-32 of the board"):
        flash_load.load_flash(
            LINK, INSTR, flash_load.FlashImage(0x1000, b"\1" * 64)
        )
    check_equal(board.holds, [True, False])


@pytest.mark.parametrize(
    ("address", "size", "message"),
    [
        (0x10, 64, "outside the instruction memory"),
        (0x1002, 64, "words"),
        (0x1FFF000 + 0x1000 - 32, 64, "outside the instruction memory"),
        (0x1000, 0, "empty"),
    ],
)
def test_a_bad_request_never_touches_the_board(
    board: Board, address: int, size: int, message: str
) -> None:
    """A janela e o alinhamento são verificados antes."""
    with pytest.raises(flash_load.FlashLoadError, match=message):
        flash_load.load_flash(
            LINK, INSTR, flash_load.FlashImage(address, b"\0" * size)
        )
    check_equal(board.calls, [])


def test_the_dump_of_a_region_reads_its_window(board: Board) -> None:
    """A RAM fica no offset da sua janela, em ordem de endereço."""
    base = DATA.offset // 4
    board.memory |= {base + 4 + i: 0x1000 + i for i in range(40)}
    data = ram_dump.dump_region(LINK, DATA, DATA.base + 16, 160)
    check_equal(struct.unpack("<40I", data), tuple(range(0x1000, 0x1028)))
    heads = [c[:4] for c in board.calls]
    check_in(("sdram_stream.tcl", "streamread", base + 4, 32), heads)
    with pytest.raises(ValueError, match="outside DATA"):
        ram_dump.dump_region(LINK, DATA, DATA.end - 4, 8)


def test_the_dump_is_saved_as_bytes_or_as_mif(tmp_path: Path) -> None:
    """`.bin` são os bytes crus, e outra extensão é um `.mif`."""
    data = struct.pack("<2I", 1, 0xDEADBEEF)
    ram_dump.save_region(tmp_path / "x.bin", DATA, DATA.base + 8, data)
    check_equal((tmp_path / "x.bin").read_bytes(), data)
    ram_dump.save_region(tmp_path / "x.mif", DATA, DATA.base + 8, data)
    text = (tmp_path / "x.mif").read_text()
    check_in("  2 : 00000001;", text)
    check_in("  3 : DEADBEEF;", text)


def test_the_ram_target_counts_from_the_window_of_the_ram(
    board: Board,
) -> None:
    """Offsets de palavra da RAM somam-se ao offset da sua janela."""
    cfg = {
        "quartus": {"data_backend": "sdram_debug"},
        "memory": {
            "sdram_windows": {
                "DATA": {"base": DATA.base, "size": DATA.size, "offset": "32M"}
            }
        },
    }
    target = ram_target.target_from_config(cfg)
    check_equal(target, SdramDebugRam(32 * 1024 * 1024 // 4))
    ram_target.write_word(LINK, target, 3, 9)
    check_equal(board.memory, {32 * 1024 * 1024 // 4 + 3: 9})
    check_equal(ram_target.read_words(LINK, target, 3, 1), [9])
    ram_zero.zero_ram(LINK, target, 4)
    check_equal(board.memory[32 * 1024 * 1024 // 4 + 3], 0)


def test_load_ram_counts_from_the_window_of_the_ram(board: Board) -> None:
    """`load-data` continua funcionando em um chip dividido."""
    segment = ram_load.Segment("binary", DATA.base + 8, struct.pack("<I", 5))
    options = ram_load.LoadOptions(chip_words=DATA.offset // 4)
    ram_load.load_ram(LINK, [segment], DATA.base, None, options)
    check_equal(board.memory, {DATA.offset // 4 + 2: 5})


def test_the_rom_method_sdram_debug_writes_the_flash_window(
    board: Board, tmp_path: Path
) -> None:
    """`quartus.instr_write_method: sdram_debug` carrega o `.mif`."""
    mif = tmp_path / "flash.mif"
    lines = [f"  {0x1000 // 4 + i:X} : {i + 1:08X};" for i in range(40)]
    mif.write_text(
        "WIDTH=32;\nDEPTH=1024;\nADDRESS_RADIX=HEX;\nDATA_RADIX=HEX;\n"
        "CONTENT BEGIN\n" + "\n".join(lines) + "\nEND;\n"
    )
    cfg = {
        "quartus": {"instr_write_method": "sdram_debug"},
        "memory": {
            "sdram_windows": {
                "INSTR": {"base": 0x1000, "size": 0x1FFF000, "offset": 0x1000}
            }
        },
    }
    check_equal(rom_writer.method_from_config(cfg), "sdram_debug")
    restarted = rom_writer.write_rom_configured(LINK, cfg, mif)
    check(restarted, "the release of the hold restarts the core")
    check_equal(board.memory[0x1000 // 4 + 39], 40)
    check_equal(board.holds, [True, False])


def test_the_elf_segments_become_a_bank_image(tmp_path: Path) -> None:
    """O programa de um banco é ligado depois da página de header."""
    path = tmp_path / "app.elf"
    path.write_bytes(build_elf([(0x1100, bytes(range(1, 65)))]))
    segments = flash_load.load_segments(path)
    check_equal([s.address for s in segments], [0x1100])
    first, payload = flash_load.flat_binary(segments)
    check_equal((first, payload), (0x1100, bytes(range(1, 65))))
    bad = tmp_path / "bad.elf"
    bad.write_bytes(b"not an elf")
    with pytest.raises(flash_load.ElfError):
        flash_load.load_segments(bad)
