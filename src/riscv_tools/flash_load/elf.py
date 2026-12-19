"""Lê os segmentos carregáveis de um ELF de 32 bits little-endian."""

import struct
from dataclasses import dataclass
from pathlib import Path

_ELF_MAGIC = b"\x7fELF"
_CLASS_32 = 1
_LITTLE = 1
_PT_LOAD = 1
# Teto do binário contínuo quando o destino não dá o seu tamanho.
MAX_IMAGE_BYTES = 64 * 1024 * 1024
_HEADER = struct.Struct("<16xHHIIIIIHHHHHH")
_PROGRAM = struct.Struct("<IIIIIIII")


class ElfError(ValueError):
    """O arquivo não é um ELF de 32 bits little-endian utilizável."""


@dataclass(frozen=True)
class ElfSegment:
    """Um segmento carregável.

    Parameters
    ----------
    address : int
        O endereço de carga (`p_paddr`), onde o byte 0 do segmento vai.
    data : bytes
        Os `p_filesz` bytes do arquivo.
    """

    address: int
    data: bytes


def _check_header(path: Path, blob: bytes) -> None:
    """Confere que o arquivo é um ELF32 little-endian.

    Parameters
    ----------
    path : Path
        O arquivo, para a mensagem.
    blob : bytes
        O conteúdo.

    Raises
    ------
    ElfError
        Se não é ELF, ou não é de 32 bits little-endian.
    """
    if blob[:4] != _ELF_MAGIC or len(blob) < _HEADER.size:
        raise ElfError(f"{path}: not an ELF file")
    if blob[4] != _CLASS_32 or blob[5] != _LITTLE:
        raise ElfError(f"{path}: only 32-bit little-endian ELF is read")


def _segment_at(path: Path, blob: bytes, start: int) -> ElfSegment | None:
    """Lê um cabeçalho de programa e devolve o segmento carregável.

    Parameters
    ----------
    path : Path
        O arquivo, para a mensagem.
    blob : bytes
        O conteúdo.
    start : int
        O deslocamento do cabeçalho de programa.

    Returns
    -------
    ElfSegment or None
        O segmento `PT_LOAD` com conteúdo; `None` para os outros.

    Raises
    ------
    ElfError
        Se o cabeçalho ou o segmento passa do fim do arquivo.
    """
    if start + _PROGRAM.size > len(blob):
        raise ElfError(f"{path}: truncated program header table")
    kind, offset, _, paddr, filesz, *_ = _PROGRAM.unpack_from(blob, start)
    if kind != _PT_LOAD or not filesz:
        return None
    if offset + filesz > len(blob):
        raise ElfError(f"{path}: segment beyond the end of the file")
    return ElfSegment(paddr, blob[offset : offset + filesz])


def load_segments(path: Path) -> list[ElfSegment]:
    """Lê os segmentos `PT_LOAD` com conteúdo.

    Parameters
    ----------
    path : Path
        O ELF.

    Returns
    -------
    list of ElfSegment
        Os segmentos, por endereço de carga crescente.

    Raises
    ------
    ElfError
        Se o arquivo não é ELF32 little-endian ou está truncado.
    """
    blob = path.read_bytes()
    _check_header(path, blob)
    fields = _HEADER.unpack_from(blob)
    phoff, phentsize, phnum = fields[4], fields[8], fields[9]
    found = [
        _segment_at(path, blob, phoff + index * phentsize)
        for index in range(phnum)
    ]
    loaded = [s for s in found if s is not None]
    return sorted(loaded, key=lambda s: s.address)


def flat_binary(
    segments: list[ElfSegment], limit: int = MAX_IMAGE_BYTES
) -> tuple[int, bytes]:
    """Junta os segmentos num binário contínuo, com zeros nos vãos.

    Parameters
    ----------
    segments : list of ElfSegment
        Os segmentos, por endereço crescente.
    limit : int, optional
        O maior binário aceito, em bytes.

    Returns
    -------
    tuple of (int, bytes)
        O endereço do primeiro byte e o binário.

    Raises
    ------
    ElfError
        Se não há segmento, se dois se sobrepõem ou se o binário passa
        de `limit`.
    """
    if not segments:
        raise ElfError("the ELF has no loadable segment")
    first = segments[0].address
    image = bytearray()
    for segment in segments:
        gap = segment.address - first - len(image)
        if gap < 0:
            raise ElfError(f"segments overlap at 0x{segment.address:08x}")
        end = segment.address - first + len(segment.data)
        if end > limit:
            raise ElfError(
                f"the segment at 0x{segment.address:08x} ends {end} bytes "
                f"after the first one, over the limit of {limit}"
            )
        image += bytes(gap)
        image += segment.data
    return first, bytes(image)
