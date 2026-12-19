"""Separa e monta os bytes de uma mensagem da N-Trace 1.0.

Cada byte leva dois bits de MSEO (os menos significativos) e seis de
MDO. Uma mensagem vira uma lista de trechos ``(valor, bits)``, um por
campo de tamanho variável, com os campos fixos no começo do primeiro
trecho ou do trecho em que aparecem.
"""

from collections.abc import Iterator
from dataclasses import dataclass

IDLE = 0xFF
MDO_BITS = 6
_END_FIELD = 0b01
_RESERVED = 0b10
_END_MESSAGE = 0b11


class TraceError(ValueError):
    """O fluxo de trace não segue a N-Trace ou não combina com o ELF."""


@dataclass(frozen=True)
class Frame:
    """Bytes de uma mensagem, já reunidos em trechos.

    Attributes
    ----------
    offset : int
        Posição do primeiro byte no fluxo.
    segments : tuple[tuple[int, int], ...]
        Valor e largura em bits de cada trecho, na ordem de envio.
    """

    offset: int
    segments: tuple[tuple[int, int], ...]


def split_frames(data: bytes, wrapped: bool = False) -> Iterator[Frame]:
    """Percorre o fluxo e devolve uma mensagem de cada vez.

    A mensagem incompleta no final é descartada.

    Parameters
    ----------
    data : bytes
        Fluxo capturado.
    wrapped : bool, optional
        O fluxo começa no meio de uma mensagem (memória circular que
        deu a volta), que é descartada.

    Returns
    -------
    Iterator[Frame]
        Mensagens completas.
    """
    for start, end in _spans(data, wrapped):
        yield Frame(start, _segments(data[start:end]))


def _spans(data: bytes, wrapped: bool) -> Iterator[tuple[int, int]]:
    """Início e fim de cada mensagem completa.

    Yields
    ------
    tuple[int, int]
        Posição do primeiro byte e a seguinte à do último.

    Raises
    ------
    TraceError
        Se um byte usa o código de MSEO reservado.
    """
    start: int | None = None
    previous = 0 if wrapped else _END_MESSAGE
    for offset, byte in enumerate(data):
        mseo = byte & 0b11
        if mseo == _RESERVED:
            raise TraceError(f"byte {offset}: MSEO reservado")
        if start is None and previous == _END_MESSAGE and mseo == 0:
            start = offset
        previous = mseo
        if start is not None and mseo == _END_MESSAGE:
            yield start, offset + 1
            start = None


def _segments(message: bytes) -> tuple[tuple[int, int], ...]:
    """Junta o MDO dos bytes em trechos.

    Returns
    -------
    tuple[tuple[int, int], ...]
        Valor e largura de cada trecho.
    """
    segments: list[tuple[int, int]] = []
    value = 0
    bits = 0
    for byte in message:
        value |= (byte >> 2) << bits
        bits += MDO_BITS
        if byte & 0b11:
            segments.append((value, bits))
            value, bits = 0, 0
    return tuple(segments)


class FieldReader:
    """Lê os campos de uma mensagem na ordem em que foram enviados."""

    def __init__(self, frame: Frame) -> None:
        """Começa a leitura no primeiro bit da mensagem.

        Parameters
        ----------
        frame : Frame
            Mensagem a ler.
        """
        self.frame = frame
        self._index = 0
        self._used = 0

    def more(self) -> bool:
        """Diz se ainda há trechos por ler.

        Returns
        -------
        bool
            Verdadeiro enquanto sobrar algum campo.
        """
        return self._index < len(self.frame.segments)

    def _current(self) -> tuple[int, int]:
        if not self.more():
            raise TraceError(f"byte {self.frame.offset}: mensagem curta")
        value, bits = self.frame.segments[self._index]
        return value >> self._used, bits - self._used

    def fixed(self, width: int) -> int:
        """Lê um campo de largura fixa.

        Parameters
        ----------
        width : int
            Largura em bits.

        Returns
        -------
        int
            Valor do campo.

        Raises
        ------
        TraceError
            Se a mensagem acabar antes do campo.
        """
        value, available = self._current()
        if available < width:
            raise TraceError(f"byte {self.frame.offset}: campo cortado")
        self._used += width
        return value & ((1 << width) - 1)

    def variable(self) -> tuple[int, int]:
        """Lê um campo de largura variável.

        Returns
        -------
        tuple[int, int]
            Valor e número de bits transmitidos.

        Raises
        ------
        TraceError
            Se a mensagem acabar antes do campo.
        """
        value, available = self._current()
        if not available:
            raise TraceError(f"byte {self.frame.offset}: mensagem curta")
        self._index += 1
        self._used = 0
        return value, available


class FrameWriter:
    """Monta os bytes de uma mensagem, campo a campo."""

    def __init__(self) -> None:
        """Começa uma mensagem vazia."""
        self._out = bytearray()
        self._value = 0
        self._bits = 0

    def fixed(self, value: int, width: int) -> None:
        """Acrescenta um campo de largura fixa.

        Parameters
        ----------
        value : int
            Valor do campo.
        width : int
            Largura em bits.
        """
        self._value |= (value & ((1 << width) - 1)) << self._bits
        self._bits += width

    def variable(self, value: int, width: int | None = None) -> None:
        """Acrescenta um campo de largura variável e fecha o trecho.

        Parameters
        ----------
        value : int
            Valor do campo, sem sinal.
        width : int | None, optional
            Bits a transmitir; por padrão, os bits significativos.
        """
        width = max(value.bit_length(), 1) if width is None else width
        self.fixed(value, width)
        self._flush(_END_FIELD)

    def _flush(self, mseo: int) -> None:
        count = max(-(-self._bits // MDO_BITS), 1)
        for index in range(count):
            mdo = (self._value >> (index * MDO_BITS)) & 0x3F
            mark = mseo if index == count - 1 else 0
            self._out.append((mdo << 2) | mark)
        self._value, self._bits = 0, 0

    def finish(self) -> bytes:
        """Marca o último byte como fim da mensagem.

        Returns
        -------
        bytes
            Mensagem pronta.
        """
        if self._bits:
            self._flush(_END_MESSAGE)
        else:
            self._out[-1] |= _END_MESSAGE
        return bytes(self._out)
