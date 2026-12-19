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
    """

    def __init__(self, encoder: int, ram: int, size: int = 32) -> None:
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
        if address in (self.encoder, self.ram):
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
