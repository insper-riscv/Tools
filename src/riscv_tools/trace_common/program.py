"""As instruções de um ELF, por endereço."""

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from riscv_tools.trace_common.instruction import Instruction, decode

_MAGIC = b"\x7fELF"
_LOAD = 1
_EXECUTE = 1
_CLASS_64 = 2
_RISCV = 243
_WIDE = 3
# A arquitetura que o compilador grava em `.riscv.attributes`.
_ARCH = re.compile(rb"rv(?:32|64)[a-z0-9_]+(?=\x00)")
# `D` e `Zcd` usam a codificação que Zcmp e Zcmt reaproveitam.
_DOUBLE = re.compile(rb"_(?:d[0-9]|zcd[0-9])")


@dataclass(init=False)
class Program:
    """O código executável de um programa.

    Parameters
    ----------
    segments : list of tuple of (int, bytes)
        Endereço e conteúdo de cada trecho executável.
    xlen : int, optional
        32 ou 64.
    zcm : bool, optional
        Falso num programa com `D`, que não tem Zcmp nem Zcmt.
    """

    segments: list[tuple[int, bytes]]
    xlen: int
    zcm: bool
    _cache: dict[int, Instruction]

    def __init__(
        self,
        segments: list[tuple[int, bytes]],
        xlen: int = 32,
        zcm: bool = True,
    ) -> None:
        self.segments = segments
        self.xlen = xlen
        self.zcm = zcm
        self._cache = {}

    def instruction(self, address: int) -> Instruction:
        """Dá a instrução de um endereço.

        Parameters
        ----------
        address : int
            O endereço.

        Returns
        -------
        Instruction
            A instrução.

        Raises
        ------
        ValueError
            O endereço está fora do código.
        """
        found = self._cache.get(address)
        if found is not None:
            return found
        for start, data in self.segments:
            offset = address - start
            if 0 <= offset <= len(data) - 2:
                word = int.from_bytes(data[offset : offset + 4], "little")
                if word & _WIDE == _WIDE and offset + 4 > len(data):
                    break
                found = decode(address, word, self.xlen, self.zcm)
                self._cache[address] = found
                return found
        raise ValueError(f"no code at address {address:#x}")


class _Layout(NamedTuple):
    """Onde estão os campos de uma classe de ELF.

    `word` é o formato de um endereço; `table_at` e `entry_size_at`
    ficam no cabeçalho do arquivo e os demais no de programa.
    """

    word: str
    table_at: int
    entry_size_at: int
    flags: int
    offset: int
    address: int
    size: int


_LAYOUTS = {
    1: _Layout("<I", 28, 42, 24, 4, 8, 16),
    2: _Layout("<Q", 32, 54, 4, 8, 16, 32),
}


def _read(data: bytes, form: str, offset: int) -> int:
    """Lê um inteiro do arquivo."""
    return int(struct.unpack_from(form, data, offset)[0])


def _segment(
    data: bytes, at: int, layout: _Layout
) -> tuple[int, bytes] | None:
    """Lê um cabeçalho de programa; dá o trecho se for executável."""
    loaded = _read(data, "<I", at) == _LOAD
    if not loaded or not _read(data, "<I", at + layout.flags) & _EXECUTE:
        return None
    offset = _read(data, layout.word, at + layout.offset)
    size = _read(data, layout.word, at + layout.size)
    address = _read(data, layout.word, at + layout.address)
    if offset + size > len(data):
        raise struct.error("segment past the end of the file")
    return address, data[offset : offset + size]


def _segments(data: bytes, layout: _Layout) -> list[tuple[int, bytes]]:
    """Lê os trechos executáveis."""
    table = _read(data, layout.word, layout.table_at)
    entry = _read(data, "<H", layout.entry_size_at)
    count = _read(data, "<H", layout.entry_size_at + 2)
    found = (
        _segment(data, table + index * entry, layout) for index in range(count)
    )
    return [segment for segment in found if segment is not None]


def _has_zcm(data: bytes) -> bool:
    """Diz se o quadrante 2 pode ser de Zcmp e Zcmt."""
    found = _ARCH.search(data)
    return found is None or not _DOUBLE.search(found.group())


def load_program(elf: Path) -> Program:
    """Lê o código de um ELF little-endian de 32 ou 64 bits.

    Parameters
    ----------
    elf : Path
        O programa.

    Returns
    -------
    Program
        O código.

    Raises
    ------
    ValueError
        O arquivo não é um ELF little-endian de RISC-V com código.
    """
    data = elf.read_bytes()
    if data[:4] != _MAGIC or data[4:5] not in (b"\x01", b"\x02"):
        raise ValueError(f"{elf} is not an ELF file")
    if data[5:6] != b"\x01":
        raise ValueError(f"{elf} is not little-endian")
    kind = data[4]
    if int.from_bytes(data[18:20], "little") != _RISCV:
        raise ValueError(f"{elf} is not a RISC-V program")
    try:
        segments = _segments(data, _LAYOUTS[kind])
    except struct.error as error:
        raise ValueError(f"{elf} is truncated") from error
    if not segments:
        raise ValueError(f"{elf} has no executable segment")
    xlen = 64 if kind == _CLASS_64 else 32
    return Program(segments, xlen, _has_zcm(data))
