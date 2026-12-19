"""Read the loadable segments of an ACT4 ELF."""

import struct
from pathlib import Path

_ELF_MAGIC = b"\x7fELF"


# Classe ELF32 e dados em little-endian, nos bytes 4 e 5.
_CLASS32_LITTLE = b"\x01\x01"


_PT_LOAD = 1


_ELF32_HEADER = struct.Struct("<16xHHIIIIIHHHHHH")


_ELF32_PHDR = struct.Struct("<IIIIIIII")


def read_elf32(elf: Path) -> bytes:
    """Read a little-endian 32-bit ELF, checking its header.

    Parameters
    ----------
    elf : Path
        The ELF file.

    Returns
    -------
    bytes
        The contents of the file.

    Raises
    ------
    ValueError
        The file is not a little-endian 32-bit ELF with a whole header.
    """
    data = elf.read_bytes()
    if (
        len(data) < _ELF32_HEADER.size
        or data[:4] != _ELF_MAGIC
        or data[4:6] != _CLASS32_LITTLE
    ):
        raise ValueError(f"{elf} is not a little-endian 32-bit ELF")
    return data


def load_segments(elf: Path) -> list[tuple[int, bytes]]:
    """Read the loadable segments of a little-endian 32-bit ELF.

    Parameters
    ----------
    elf : Path
        The ELF file.

    Returns
    -------
    list of (int, bytes)
        The physical address and the file contents of every `PT_LOAD`
        segment that has contents. Segments that only reserve zeroed
        space (`.bss`, the HTIF words) have none.
    """
    data = read_elf32(elf)
    fields = _ELF32_HEADER.unpack_from(data)
    phoff, phentsize, phnum = fields[4], fields[8], fields[9]
    segments: list[tuple[int, bytes]] = []
    for index in range(phnum):
        phdr = _ELF32_PHDR.unpack_from(data, phoff + index * phentsize)
        kind, offset, paddr, filesz = phdr[0], phdr[1], phdr[3], phdr[4]
        if kind == _PT_LOAD and filesz:
            segments.append((paddr, data[offset : offset + filesz]))
    return segments


def region_image(
    segments: list[tuple[int, bytes]], start: int, end: int
) -> bytes:
    """Build the flat image of the range `[start, end)` from segments.

    Parameters
    ----------
    segments : list of (int, bytes)
        The result of `load_segments`.
    start, end : int
        The first address of the range and the first address past it.

    Returns
    -------
    bytes
        The bytes of the range from `start` to the last byte any segment
        puts there, with zeros between segments; empty if no segment
        touches the range.
    """
    image = bytearray()
    for address, contents in segments:
        low, high = max(address, start), min(address + len(contents), end)
        if low >= high:
            continue
        if len(image) < high - start:
            image.extend(bytes(high - start - len(image)))
        image[low - start : high - start] = contents[
            low - address : high - address
        ]
    return bytes(image)
