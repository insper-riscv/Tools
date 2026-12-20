"""certify: os leitores de ELF recusam o que não é ELF32 válido."""

import struct
from pathlib import Path

import pytest
from support import build_elf, check_equal

from riscv_tools.certify.segments import load_segments
from riscv_tools.certify.symbols import elf_symbol


def _elf64() -> bytes:
    """Retorna um ELF que se declara de 64 bits."""
    data = bytearray(build_elf([(0, b"\0")], {"tohost": 8}))
    data[4] = 2
    return bytes(data)


def _big_endian() -> bytes:
    """Retorna um ELF que se declara big-endian."""
    data = bytearray(build_elf([(0, b"\0")], {"tohost": 8}))
    data[5] = 2
    return bytes(data)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\x7fELF",
        b"\x7fELF\x01\x01",
        b"junk" * 20,
        _elf64(),
        _big_endian(),
    ],
    ids=["empty", "magic-only", "short-header", "not-elf", "64-bit", "be"],
)
def test_a_file_that_is_not_an_elf32_is_refused(
    tmp_path: Path, content: bytes
) -> None:
    """Os dois leitores levantam ValueError, citando o arquivo."""
    elf = tmp_path / "bad.elf"
    elf.write_bytes(content)
    with pytest.raises(ValueError, match=r"bad\.elf"):
        load_segments(elf)
    with pytest.raises(ValueError, match=r"bad\.elf"):
        elf_symbol(elf, "tohost")


def test_an_undefined_symbol_is_not_an_address(tmp_path: Path) -> None:
    """Um símbolo da seção SHN_UNDEF é ignorado."""
    data = bytearray(build_elf([(0, b"\0")], {"tohost": 8}))
    defined = struct.pack("<IIIBBH", 1, 8, 4, 0, 0, 1)
    at = data.index(defined)
    data[at : at + len(defined)] = struct.pack("<IIIBBH", 1, 0, 0, 0, 0, 0)
    elf = tmp_path / "t.elf"
    elf.write_bytes(bytes(data))
    with pytest.raises(KeyError, match="tohost"):
        elf_symbol(elf, "tohost")


def test_a_defined_symbol_is_still_read(tmp_path: Path) -> None:
    """A verificação não muda um ELF válido."""
    elf = tmp_path / "t.elf"
    elf.write_bytes(build_elf([(0, b"\0")], {"tohost": 8}))
    check_equal(elf_symbol(elf, "tohost"), 8)
