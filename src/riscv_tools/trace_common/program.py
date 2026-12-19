"""As instruções de um ELF, por endereço."""

import struct
from pathlib import Path

from riscv_tools.trace_common.instruction import Instruction, decode

_MAGIC = b"\x7fELF"
_LOAD = 1
_EXECUTE = 1
_CLASS_64 = 2
# Por classe: onde estão `e_phoff`, `e_phentsize` e os campos do
# cabeçalho de programa (`p_type`, `p_flags`, `p_offset`, `p_vaddr`,
# `p_filesz`).
_LAYOUTS = {
    1: ("<I", 28, 42, ("<I", 0), ("<I", 24), ("<I", 4), ("<I", 8), 16),
    2: ("<Q", 32, 54, ("<I", 0), ("<I", 4), ("<Q", 8), ("<Q", 16), 32),
}


class Program:
    """O código executável de um programa.

    Parameters
    ----------
    segments : list of tuple of (int, bytes)
        Endereço e conteúdo de cada trecho executável.
    xlen : int, optional
        32 ou 64.
    """

    def __init__(
        self, segments: list[tuple[int, bytes]], xlen: int = 32
    ) -> None:
        self.segments = segments
        self.xlen = xlen
        self._cache: dict[int, Instruction] = {}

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
                found = decode(address, word, self.xlen)
                self._cache[address] = found
                return found
        raise ValueError(f"no code at address {address:#x}")


def _read(data: bytes, form: str, offset: int) -> int:
    """Lê um inteiro do arquivo."""
    return int(struct.unpack_from(form, data, offset)[0])


def _segments(data: bytes, kind: int) -> list[tuple[int, bytes]]:
    """Lê os cabeçalhos de programa executáveis."""
    word, table_at, size_at, p_type, p_flags, p_offset, p_vaddr, size_in = (
        _LAYOUTS[kind]
    )
    table = _read(data, word, table_at)
    entry = _read(data, "<H", size_at)
    count = _read(data, "<H", size_at + 2)
    segments: list[tuple[int, bytes]] = []
    for index in range(count):
        at = table + index * entry
        loaded = _read(data, p_type[0], at + p_type[1]) == _LOAD
        if not loaded or not _read(data, p_flags[0], at + p_flags[1]) & (
            _EXECUTE
        ):
            continue
        offset = _read(data, p_offset[0], at + p_offset[1])
        size = _read(data, word, at + size_in)
        address = _read(data, p_vaddr[0], at + p_vaddr[1])
        segments.append((address, data[offset : offset + size]))
    return segments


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
        O arquivo não é um ELF little-endian com código.
    """
    data = elf.read_bytes()
    if data[:4] != _MAGIC or data[4:5] not in (b"\x01", b"\x02"):
        raise ValueError(f"{elf} is not an ELF file")
    if data[5:6] != b"\x01":
        raise ValueError(f"{elf} is not little-endian")
    kind = data[4]
    try:
        segments = _segments(data, kind)
    except struct.error as error:
        raise ValueError(f"{elf} is truncated") from error
    if not segments:
        raise ValueError(f"{elf} has no executable segment")
    return Program(segments, 64 if kind == _CLASS_64 else 32)
