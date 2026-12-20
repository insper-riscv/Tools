"""Lê o endereço de um símbolo da tabela de um ELF de 32 bits."""

import struct
from collections.abc import Iterator
from pathlib import Path

from riscv_tools.certify.segments import read_elf32

_SHT_SYMTAB = 2


# Seção dos símbolos que o arquivo usa e não define.
_SHN_UNDEF = 0


_ELF32_SHDR = struct.Struct("<IIIIIIIIII")


_ELF32_SYM = struct.Struct("<IIIBBH")


_ELF32_HEADER_SHOFF = struct.Struct("<I")


_ELF32_SHENT = struct.Struct("<HH")


_E_SHOFF_OFFSET = 32


_E_SHENTSIZE_OFFSET = 46


def elf_symbol(elf: Path, name: str) -> int:
    """Lê o endereço de um símbolo da tabela de um ELF de 32 bits.

    Parameters
    ----------
    elf : Path
        O arquivo ELF.
    name : str
        O símbolo, por exemplo `tohost`.

    Returns
    -------
    int
        O endereço do símbolo.

    Raises
    ------
    KeyError
        O ELF não define um símbolo com esse nome.
    ValueError
        O arquivo não é um ELF de 32 bits little-endian.
    """
    data = read_elf32(elf)
    for table in _symbol_tables(data):
        for sym_name, value in _symbols(data, table):
            if sym_name == name:
                return value
    raise KeyError(f"{elf} has no symbol {name!r}")


def _symbol_tables(data: bytes) -> Iterator[tuple[int, int, int, int]]:
    """Acha as tabelas de símbolos de um ELF de 32 bits.

    Parameters
    ----------
    data : bytes
        O conteúdo do ELF.

    Yields
    ------
    tuple of int
        Para cada seção `SHT_SYMTAB`, o offset em arquivo e o tamanho
        das entradas, o tamanho de cada entrada e o offset em arquivo da
        tabela de strings.
    """
    (shoff,) = _ELF32_HEADER_SHOFF.unpack_from(data, _E_SHOFF_OFFSET)
    shentsize, shnum = _ELF32_SHENT.unpack_from(data, _E_SHENTSIZE_OFFSET)
    for index in range(shnum):
        header = _ELF32_SHDR.unpack_from(data, shoff + index * shentsize)
        kind, offset, size, link, entsize = (
            header[1],
            header[4],
            header[5],
            header[6],
            header[9],
        )
        if kind != _SHT_SYMTAB or not entsize:
            continue
        str_header = _ELF32_SHDR.unpack_from(data, shoff + link * shentsize)
        yield offset, size, entsize, str_header[4]


def _symbols(
    data: bytes, table: tuple[int, int, int, int]
) -> Iterator[tuple[str, int]]:
    """Lista os símbolos de uma tabela de símbolos.

    Parameters
    ----------
    data : bytes
        O conteúdo do ELF.
    table : tuple of int
        Um item de `_symbol_tables`.

    Yields
    ------
    tuple of (str, int)
        O nome e o endereço de cada símbolo.
    """
    offset, size, entsize, str_offset = table
    for sym in range(size // entsize):
        sym_name, value, _, _, _, section = _ELF32_SYM.unpack_from(
            data, offset + sym * entsize
        )
        if section == _SHN_UNDEF:
            continue
        end = data.index(b"\0", str_offset + sym_name)
        yield data[str_offset + sym_name : end].decode(), value
