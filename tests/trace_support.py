"""Ajuda dos testes do trace: um ELF mínimo e um alvo de mentira."""

import struct
from pathlib import Path

BASE = 0x80000000
# Bits 1 e 0 de uma instrução de 32 bits.
_WIDE = 3


def write_elf(path: Path, code: bytes, address: int = BASE) -> Path:
    """Escreve um ELF32 com um só trecho executável.

    Parameters
    ----------
    path : Path
        Onde escrever.
    code : bytes
        As instruções.
    address : int, optional
        Onde elas são carregadas.

    Returns
    -------
    Path
        O mesmo caminho.
    """
    header = struct.pack(
        "<4sBBB9xHHIIIIIHHHHHH",
        b"\x7fELF",
        1,
        1,
        1,
        2,
        243,
        1,
        address,
        52,
        0,
        0,
        52,
        32,
        1,
        0,
        0,
        0,
    )
    program = struct.pack(
        "<IIIIIIII", 1, 84, address, address, len(code), len(code), 5, 4
    )
    path.write_bytes(header + program + code)
    return path


def add_symbol(path: Path, name: bytes, value: int) -> Path:
    """Acrescenta a um ELF de `write_elf` um símbolo.

    Parameters
    ----------
    path : Path
        O ELF.
    name : bytes
        O nome.
    value : int
        O endereço.

    Returns
    -------
    Path
        O mesmo caminho.
    """
    data = bytearray(path.read_bytes())
    names = b"\0" + name + b"\0"
    names_at = len(data)
    symbol_at = names_at + len(names)
    symbol = struct.pack("<IIIBBH", 1, value, 0, 0x10, 0, 1)
    headers_at = symbol_at + len(symbol)
    empty = bytes(40)
    table = struct.pack(
        "<IIIIIIIIII", 0, 2, 0, 0, symbol_at, len(symbol), 2, 0, 4, 16
    )
    strings = struct.pack(
        "<IIIIIIIIII", 0, 3, 0, 0, names_at, len(names), 0, 0, 1, 0
    )
    struct.pack_into("<I", data, 32, headers_at)
    struct.pack_into("<HH", data, 46, 40, 3)
    path.write_bytes(bytes(data) + names + symbol + empty + table + strings)
    return path


def words(*values: int) -> bytes:
    """Junta instruções de 16 ou 32 bits.

    Parameters
    ----------
    *values : int
        As codificações; os dois bits baixos dão o tamanho.

    Returns
    -------
    bytes
        O código.
    """
    return b"".join(
        value.to_bytes(4 if value & _WIDE == _WIDE else 2, "little")
        for value in values
    )


class FakeBus:
    """Um alvo com os registradores da TCI na memória.

    Parameters
    ----------
    encoder : int
        Base do codificador.
    ram : int
        Base do destino em RAM.
    size : int
        Bytes da SRAM de trace.
    funnel : int, optional
        Base do funil, se houver.
    """

    def __init__(
        self,
        encoder: int,
        ram: int,
        size: int = 32,
        funnel: int | None = None,
    ) -> None:
        self.funnel = funnel
        self.encoder = encoder
        self.ram = ram
        self.sram = [0] * (size // 4)
        self.registers: dict[int, int] = {ram + 0x18: size - 4}
        self.writes: list[tuple[int, int]] = []

    def read32(self, address: int) -> int:
        """Lê um registrador; `trRamData` avança o ponteiro.

        Parameters
        ----------
        address : int
            O registrador.

        Returns
        -------
        int
            O valor.
        """
        if address == self.ram + 0x40:
            pointer = self.registers[self.ram + 0x28]
            self.registers[self.ram + 0x28] = pointer + 4
            return self.sram[pointer // 4]
        value = self.registers.get(address, 0)
        if address in (self.encoder, self.ram, self.funnel):
            # Sempre sem nada em trânsito.
            value |= 1 << 3
        return value

    def write32(self, address: int, value: int) -> None:
        """Escreve um registrador.

        Parameters
        ----------
        address : int
            O registrador.
        value : int
            O valor.
        """
        self.writes.append((address, value))
        self.registers[address] = value


def write_split_elf(
    path: Path, code: bytes, table: bytes, table_address: int
) -> Path:
    """Escreve um ELF32 com código e dados só de leitura separados.

    Parameters
    ----------
    path : Path
        Onde escrever.
    code : bytes
        As instruções, carregadas em `BASE` num trecho `R` e `X`.
    table : bytes
        Os dados, num trecho só `R`.
    table_address : int
        Onde os dados são carregados.

    Returns
    -------
    Path
        O mesmo caminho.
    """
    write_elf(path, b"")
    header = bytearray(path.read_bytes()[:52])
    struct.pack_into("<H", header, 44, 2)
    start = 52 + 2 * 32
    segments = (
        (start, BASE, code, 5),
        (start + len(code), table_address, table, 4),
    )
    programs = b"".join(
        struct.pack(
            "<IIIIIIII",
            1,
            offset,
            address,
            address,
            len(content),
            len(content),
            flags,
            4,
        )
        for offset, address, content, flags in segments
    )
    path.write_bytes(bytes(header) + programs + code + table)
    return path


def add_attributes(path: Path, arch: bytes) -> Path:
    """Acrescenta a um ELF de `write_elf` a seção `.riscv.attributes`.

    Parameters
    ----------
    path : Path
        O ELF.
    arch : bytes
        A arquitetura gravada nela.

    Returns
    -------
    Path
        O mesmo caminho.
    """
    data = bytearray(path.read_bytes())
    content = arch + b"\0"
    content_at = len(data)
    headers_at = content_at + len(content)
    attributes = struct.pack(
        "<IIIIIIIIII",
        0,
        0x70000003,
        0,
        0,
        content_at,
        len(content),
        0,
        0,
        1,
        0,
    )
    struct.pack_into("<I", data, 32, headers_at)
    struct.pack_into("<HH", data, 46, 40, 2)
    path.write_bytes(bytes(data) + content + bytes(40) + attributes)
    return path
