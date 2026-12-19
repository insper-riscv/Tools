"""O encapsulamento dos pacotes da E-Trace.

*Unformatted Trace & Diagnostic Data Packet Encapsulation* 1.0: um byte
de cabeçalho (`length`, `flow`, `extend`), o `srcID`, o carimbo de tempo
e a carga, que começa pelo campo `type`.
"""

from collections.abc import Iterator
from typing import NamedTuple

_LENGTH = 0x1F
_EXTEND = 0x80
# `null.idle` e `null.alignment` têm os 5 bits baixos em zero.
_LONGEST_PAYLOAD = 31


class Framing(NamedTuple):
    """Os tamanhos fixos do sistema, que o trace não informa.

    Parameters
    ----------
    source_bits : int
        Bits do `srcID`.
    time_bytes : int
        Bytes do carimbo de tempo do cabeçalho.
    type_bits : int
        Bits do campo `type`; 1 quando há trace de dados.
    """

    source_bits: int = 0
    time_bytes: int = 0
    type_bits: int = 0


class Packet(NamedTuple):
    """Um pacote sem o envelope.

    Parameters
    ----------
    value : int
        Os bits da carga, o primeiro transmitido no bit 0.
    bits : int
        Quantos bits a carga tem.
    kind : int
        Campo `type`: 0 instrução, 1 dado.
    source : int
        `srcID`.
    time : int or None
        Carimbo de tempo do cabeçalho.
    """

    value: int
    bits: int
    kind: int = 0
    source: int = 0
    time: int | None = None


def align(data: bytes, framing: Framing) -> int:
    """Acha o primeiro pacote depois de uma sequência de sincronização.

    Parameters
    ----------
    data : bytes
        O fluxo, que pode começar no meio de um pacote.
    framing : Framing
        Os tamanhos do envelope.

    Returns
    -------
    int
        O índice do primeiro byte não nulo depois de nulos suficientes,
        ou o tamanho do fluxo quando não há sincronização.
    """
    needed = _LONGEST_PAYLOAD + framing.time_bytes + framing.source_bits // 8
    run = 0
    for index, byte in enumerate(data):
        if not byte & _LENGTH:
            run += 1
            continue
        if run >= needed:
            return index
        run = 0
    return len(data)


def _open(data: bytes, header: int, framing: Framing) -> Packet:
    """Separa os campos do que vem depois do cabeçalho."""
    value = int.from_bytes(data, "little")
    bits = len(data) * 8
    source = value & ((1 << framing.source_bits) - 1)
    value >>= framing.source_bits
    bits -= framing.source_bits
    stamp = None
    if header & _EXTEND:
        if not framing.time_bytes:
            raise ValueError(
                "packet has a timestamp; give --option time-bytes=<bytes>"
            )
        width = framing.time_bytes * 8
        stamp = value & ((1 << width) - 1)
        value >>= width
        bits -= width
    kind = value & ((1 << framing.type_bits) - 1)
    value >>= framing.type_bits
    return Packet(value, bits - framing.type_bits, kind, source, stamp)


def packets(data: bytes, framing: Framing) -> Iterator[Packet]:
    """Percorre os pacotes de um fluxo, sem os nulos.

    Um pacote cortado no fim do fluxo é descartado.

    Parameters
    ----------
    data : bytes
        O fluxo, a partir do começo de um pacote.
    framing : Framing
        Os tamanhos do envelope.

    Yields
    ------
    Packet
        Cada pacote.

    Raises
    ------
    ValueError
        Um pacote tem carimbo de tempo e a largura dele é 0.
    """
    index = 0
    while index < len(data):
        header = data[index]
        index += 1
        length = header & _LENGTH
        if not length:
            continue
        size = framing.source_bits // 8 + length
        if header & _EXTEND:
            size += framing.time_bytes
        if index + size > len(data):
            return
        yield _open(data[index : index + size], header, framing)
        index += size
