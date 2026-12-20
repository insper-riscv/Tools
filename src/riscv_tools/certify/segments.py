"""Lê os segmentos carregáveis de um ELF do ACT4."""

import struct
from pathlib import Path

_ELF_MAGIC = b"\x7fELF"


# Classe ELF32 e dados em little-endian, nos bytes 4 e 5.
_CLASS32_LITTLE = b"\x01\x01"


_PT_LOAD = 1


_ELF32_HEADER = struct.Struct("<16xHHIIIIIHHHHHH")


_ELF32_PHDR = struct.Struct("<IIIIIIII")


def read_elf32(elf: Path) -> bytes:
    """Lê um ELF de 32 bits little-endian, conferindo o cabeçalho.

    Parameters
    ----------
    elf : Path
        O arquivo ELF.

    Returns
    -------
    bytes
        O conteúdo do arquivo.

    Raises
    ------
    ValueError
        O arquivo não é um ELF de 32 bits little-endian com o cabeçalho
        inteiro.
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
    """Lê os segmentos carregáveis de um ELF de 32 bits little-endian.

    Parameters
    ----------
    elf : Path
        O arquivo ELF.

    Returns
    -------
    list of (int, bytes)
        O endereço físico e o conteúdo em arquivo de cada segmento
        `PT_LOAD` que tem conteúdo. Segmentos que só reservam espaço
        zerado (`.bss`, as palavras HTIF) não têm.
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
    """Monta a imagem plana da faixa `[start, end)` dos segmentos.

    Parameters
    ----------
    segments : list of (int, bytes)
        O resultado de `load_segments`.
    start, end : int
        O primeiro endereço da faixa e o primeiro depois dela.

    Returns
    -------
    bytes
        Os bytes da faixa, de `start` até o último byte que um segmento
        põe ali, com zeros entre segmentos. Vazio se nenhum segmento
        toca a faixa.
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
