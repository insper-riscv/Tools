"""O cabeçalho da imagem de um programa em um banco, e o empacotamento.

Um banco começa por uma página de cabeçalho de `HEADER_SIZE` bytes,
seguida do programa (a carga útil). O cabeçalho tem cinco palavras
little-endian e o resto da página fica no estado apagado (0xFF). Por
isso a rotina de atualização grava primeiro a carga útil e por último a
página de cabeçalho: um banco com cabeçalho inválido é um banco cuja
atualização não terminou.

| Deslocamento | Palavra | Conteúdo |
| :--- | :--- | :--- |
| 0 | magic | `MAGIC` |
| 4 | size | bytes da carga útil, múltiplo de 4 |
| 8 | crc | CRC-32 (IEEE 802.3, como no zlib) da carga útil |
| 12 | version | versão da imagem, a mais nova é a maior |
| 16 | header_crc | CRC-32 dos primeiros 16 bytes do cabeçalho |
"""

import struct
import zlib
from dataclasses import dataclass

MAGIC = 0x52564946
HEADER_SIZE = 256
SECTOR_SIZE = 4096
ERASED = 0xFF
_FIELDS = struct.Struct("<5I")
_BODY = struct.Struct("<4I")
_WORD = 4
_MAX_WORD = 0xFFFFFFFF


class ImageError(ValueError):
    """A imagem ou o cabeçalho quebra o formato."""


@dataclass(frozen=True)
class ImageHeader:
    """Os campos de um cabeçalho válido.

    Attributes
    ----------
    size : int
        Bytes da carga útil.
    crc : int
        CRC-32 da carga útil.
    version : int
        Versão da imagem.
    """

    size: int
    crc: int
    version: int


def payload_crc(payload: bytes) -> int:
    """Calcula o CRC-32 que o cabeçalho leva.

    Parameters
    ----------
    payload : bytes
        A carga útil, já completada até um número inteiro de palavras.

    Returns
    -------
    int
        O CRC-32 como número de 32 bits sem sinal.
    """
    return zlib.crc32(payload) & _MAX_WORD


def pack(payload: bytes, version: int, bank_size: int | None = None) -> bytes:
    """Monta a imagem de um banco: a página de cabeçalho e a carga útil.

    Parameters
    ----------
    payload : bytes
        O programa como o ligador o gravou (um .bin plano).
    version : int
        Versão da imagem, de 0 a 2**32 - 2 (uma palavra apagada não é
        uma versão).
    bank_size : int, optional
        Tamanho do banco em bytes. A imagem precisa caber nele.

    Returns
    -------
    bytes
        A página de cabeçalho seguida da carga útil, completada com 0xFF
        até um número inteiro de palavras.

    Raises
    ------
    ImageError
        Se a carga útil está vazia, a versão está fora do intervalo ou a
        imagem não cabe no banco.
    """
    if not payload:
        raise ImageError("the payload is empty")
    if not 0 <= version < _MAX_WORD:
        raise ImageError(f"version {version} is out of range")
    padding = -len(payload) % _WORD
    payload += bytes([ERASED]) * padding
    if bank_size is not None and HEADER_SIZE + len(payload) > bank_size:
        raise ImageError(
            f"the image ({HEADER_SIZE + len(payload)} bytes) does not "
            f"fit in the bank ({bank_size} bytes)"
        )
    body = _BODY.pack(MAGIC, len(payload), payload_crc(payload), version)
    fields = body + struct.pack("<I", zlib.crc32(body) & _MAX_WORD)
    header = fields.ljust(HEADER_SIZE, bytes([ERASED]))
    return header + payload


def parse_header(image: bytes) -> ImageHeader:
    """Lê e valida a página de cabeçalho de uma imagem.

    Parameters
    ----------
    image : bytes
        A imagem, ou pelo menos a página de cabeçalho.

    Returns
    -------
    ImageHeader
        Os campos do cabeçalho.

    Raises
    ------
    ImageError
        Se a página é curta, o magic está errado, o CRC do cabeçalho não
        confere ou o tamanho não é um número inteiro de palavras.
    """
    if len(image) < _FIELDS.size:
        raise ImageError("the image is shorter than its header")
    magic, size, crc, version, header_crc = _FIELDS.unpack_from(image)
    if magic != MAGIC:
        raise ImageError(f"bad magic 0x{magic:08X}")
    if zlib.crc32(image[: _BODY.size]) & _MAX_WORD != header_crc:
        raise ImageError("the header CRC does not match")
    if size == 0 or size % _WORD:
        raise ImageError(f"bad payload size {size}")
    return ImageHeader(size=size, crc=crc, version=version)


def verify(image: bytes) -> ImageHeader:
    """Confere uma imagem inteira contra o cabeçalho dela.

    Parameters
    ----------
    image : bytes
        A página de cabeçalho seguida da carga útil.

    Returns
    -------
    ImageHeader
        Os campos do cabeçalho.

    Raises
    ------
    ImageError
        Se o cabeçalho é inválido, a carga útil é mais curta do que o
        cabeçalho diz ou o CRC dela não confere.
    """
    header = parse_header(image)
    payload = image[HEADER_SIZE : HEADER_SIZE + header.size]
    if len(image) < HEADER_SIZE + header.size:
        raise ImageError("the payload is shorter than the header says")
    if payload_crc(payload) != header.crc:
        raise ImageError("the payload CRC does not match")
    return header
