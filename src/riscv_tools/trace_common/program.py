"""As instruções de um ELF, por endereço."""

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from riscv_tools.trace_common.instruction import Instruction, Kind, decode

_MAGIC = b"\x7fELF"
_LOAD = 1
_EXECUTE = 1
_READ = 4
# `SHT_RISCV_ATTRIBUTES`, o tipo da seção `.riscv.attributes`.
_ATTRIBUTES = 0x70000003
_CLASS_64 = 2
_RISCV = 243
_WIDE = 3
_SYMBOL_TABLE = 2
# Nome que a psABI dá à base da tabela de saltos do Zcmt.
_TABLE_SYMBOL = b"__jvt_base$"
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
    jvt : int or None, optional
        Base da tabela de saltos. Com ela, `cm.jt` e `cm.jalt` saem como
        saltos diretos; sem ela o destino fica desconhecido.
    """

    segments: list[tuple[int, bytes]]
    xlen: int
    zcm: bool
    jvt: int | None
    # Dados só de leitura, onde a tabela de saltos também pode estar.
    data: list[tuple[int, bytes]]
    _cache: dict[int, Instruction]

    def __init__(
        self,
        segments: list[tuple[int, bytes]],
        xlen: int = 32,
        zcm: bool = True,
        jvt: int | None = None,
    ) -> None:
        self.segments = segments
        self.xlen = xlen
        self.zcm = zcm
        self.jvt = jvt
        self.data = []
        self._cache = {}

    def set_jvt(self, base: int) -> None:
        """Troca a base da tabela de saltos.

        Parameters
        ----------
        base : int
            O endereço da tabela.
        """
        self.jvt = base
        self._cache.clear()

    def _table_jump(self, found: Instruction) -> Instruction:
        """Lê da tabela o destino de um `cm.jt` ou `cm.jalt`."""
        if self.jvt is None:
            return found
        size = self.xlen // 8
        entry = self.jvt + size * ((found.word >> 2) & 0xFF)
        for start, data in (*self.segments, *self.data):
            offset = entry - start
            if 0 <= offset <= len(data) - size:
                raw = data[offset : offset + size]
                target = int.from_bytes(raw, "little") & ~1
                return found._replace(
                    kind=Kind.JUMP, offset=target - found.address
                )
        raise ValueError(f"no jump table entry at {entry:#x}")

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
        if found is None:
            found = self._cache[address] = self._decoded(address)
        return found

    def _decoded(self, address: int) -> Instruction:
        """Decodifica a instrução do trecho que tem o endereço."""
        for start, data in self.segments:
            offset = address - start
            if 0 <= offset <= len(data) - 2:
                word = int.from_bytes(data[offset : offset + 4], "little")
                if word & _WIDE == _WIDE and offset + 4 > len(data):
                    break
                found = decode(address, word, self.xlen, self.zcm)
                if found.kind is Kind.TABLE_JUMP:
                    return self._table_jump(found)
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


def _segment(data: bytes, at: int, layout: _Layout) -> tuple[int, bytes]:
    """Lê o trecho de um cabeçalho de programa."""
    offset = _read(data, layout.word, at + layout.offset)
    size = _read(data, layout.word, at + layout.size)
    address = _read(data, layout.word, at + layout.address)
    if offset + size > len(data):
        raise struct.error("segment past the end of the file")
    return address, data[offset : offset + size]


def _segments(
    data: bytes, layout: _Layout
) -> tuple[list[tuple[int, bytes]], list[tuple[int, bytes]]]:
    """Lê os trechos carregados: os executáveis e os só de leitura."""
    table = _read(data, layout.word, layout.table_at)
    entry = _read(data, "<H", layout.entry_size_at)
    count = _read(data, "<H", layout.entry_size_at + 2)
    code: list[tuple[int, bytes]] = []
    readable: list[tuple[int, bytes]] = []
    for index in range(count):
        at = table + index * entry
        if _read(data, "<I", at) != _LOAD:
            continue
        flags = _read(data, "<I", at + layout.flags)
        if flags & _EXECUTE:
            code.append(_segment(data, at, layout))
        elif flags & _READ:
            readable.append(_segment(data, at, layout))
    return code, readable


class _Sections(NamedTuple):
    """Onde estão os campos das seções e dos símbolos de um ELF."""

    table_at: int
    entry_size_at: int
    header: str
    symbol: str
    # Posição do valor na entrada de um símbolo.
    value: int


_SECTIONS = {
    1: _Sections(32, 46, "<IIIIIIIIII", "<IIIBBH", 1),
    2: _Sections(40, 58, "<IIQQQQIIQQ", "<IBBHQQ", 4),
}


def _headers(data: bytes, layout: _Layout, kind: int) -> list[tuple[int, ...]]:
    """Lê os cabeçalhos de seção."""
    fields = _SECTIONS[kind]
    table = _read(data, layout.word, fields.table_at)
    entry = _read(data, "<H", fields.entry_size_at)
    count = _read(data, "<H", fields.entry_size_at + 2)
    return [
        struct.unpack_from(fields.header, data, table + index * entry)
        for index in range(count)
    ]


def _jump_table(data: bytes, layout: _Layout, kind: int) -> int | None:
    """Acha o símbolo `__jvt_base$`, se o ELF tiver símbolos."""
    fields = _SECTIONS[kind]
    headers = _headers(data, layout, kind)
    for header in headers:
        _, section, _, _, offset, size, link, _, _, entry = header
        if section != _SYMBOL_TABLE or not entry:
            continue
        names = headers[link][4]
        for at in range(offset, offset + size, entry):
            symbol = struct.unpack_from(fields.symbol, data, at)
            start = names + symbol[0]
            if data[start : data.find(b"\0", start)] == _TABLE_SYMBOL:
                return int(symbol[fields.value])
    return None


def _attributes(data: bytes, layout: _Layout, kind: int) -> bytes:
    """Dá o conteúdo da seção `.riscv.attributes`, vazio sem ela."""
    return b"".join(
        data[header[4] : header[4] + header[5]]
        for header in _headers(data, layout, kind)
        if header[1] == _ATTRIBUTES
    )


def _has_zcm(attributes: bytes) -> bool:
    """Diz se o quadrante 2 pode ser de Zcmp e Zcmt."""
    found = _ARCH.search(attributes)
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
        segments, readable = _segments(data, _LAYOUTS[kind])
        jvt = _jump_table(data, _LAYOUTS[kind], kind)
        zcm = _has_zcm(_attributes(data, _LAYOUTS[kind], kind))
    except (struct.error, IndexError) as error:
        raise ValueError(f"{elf} is truncated") from error
    if not segments:
        raise ValueError(f"{elf} has no executable segment")
    xlen = 64 if kind == _CLASS_64 else 32
    program = Program(segments, xlen, zcm, jvt)
    program.data = readable
    return program
