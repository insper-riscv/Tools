"""As mensagens da N-Trace 1.0 e o formato de cada uma."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from enum import IntEnum

from riscv_tools.ntrace.framing import (
    FieldReader,
    Frame,
    FrameWriter,
    split_frames,
)

_TCODE_BITS = 6


class Tcode(IntEnum):
    """Código de transporte de cada mensagem."""

    OWNERSHIP = 2
    DIRECT_BRANCH = 3
    INDIRECT_BRANCH = 4
    ERROR = 8
    PROG_TRACE_SYNC = 9
    DIRECT_BRANCH_SYNC = 11
    INDIRECT_BRANCH_SYNC = 12
    RESOURCE_FULL = 27
    INDIRECT_BRANCH_HIST = 28
    INDIRECT_BRANCH_HIST_SYNC = 29
    REPEAT_BRANCH = 30
    PROG_TRACE_CORRELATION = 33


# Campos de cada mensagem depois do TCODE e do SRC, sem o TSTAMP. A
# largura None é um campo de tamanho variável.
_Layout = tuple[tuple[str, int | None], ...]
_LAYOUTS: Mapping[Tcode, _Layout] = {
    Tcode.OWNERSHIP: (("process", None),),
    Tcode.DIRECT_BRANCH: (("icnt", None),),
    Tcode.INDIRECT_BRANCH: (("btype", 2), ("icnt", None), ("uaddr", None)),
    Tcode.ERROR: (("etype", 4), ("ecode", None)),
    Tcode.PROG_TRACE_SYNC: (("sync", 4), ("icnt", None), ("faddr", None)),
    Tcode.DIRECT_BRANCH_SYNC: (("sync", 4), ("icnt", None), ("faddr", None)),
    Tcode.INDIRECT_BRANCH_SYNC: (
        ("sync", 4),
        ("btype", 2),
        ("icnt", None),
        ("faddr", None),
    ),
    Tcode.RESOURCE_FULL: (("rcode", 4), ("rdata", None)),
    Tcode.INDIRECT_BRANCH_HIST: (
        ("btype", 2),
        ("icnt", None),
        ("uaddr", None),
        ("hist", None),
    ),
    Tcode.INDIRECT_BRANCH_HIST_SYNC: (
        ("sync", 4),
        ("btype", 2),
        ("icnt", None),
        ("faddr", None),
        ("hist", None),
    ),
    Tcode.REPEAT_BRANCH: (("bcnt", None),),
    Tcode.PROG_TRACE_CORRELATION: (
        ("evcode", 4),
        ("cdf", 2),
        ("icnt", None),
    ),
}

# Campos que só existem quando outro campo tem um valor.
_CONDITIONAL: Mapping[Tcode, tuple[str, int, str]] = {
    Tcode.RESOURCE_FULL: ("rcode", 2, "hrepeat"),
    Tcode.PROG_TRACE_CORRELATION: ("cdf", 1, "hist"),
}


@dataclass(frozen=True)
class Message:
    """Uma mensagem da N-Trace.

    Attributes
    ----------
    tcode : int
        Código de transporte; os reservados e os do fabricante são
        mantidos para aparecer na listagem.
    fields : Mapping[str, int]
        Valor de cada campo presente, pelo nome em minúsculas.
    src : int
        Fonte, 0 quando o campo não é transmitido.
    tstamp : int | None
        Carimbo de tempo como foi transmitido.
    address_bits : int
        Bits transmitidos no campo de endereço, para estender os altos.
    offset : int
        Posição da mensagem no fluxo.
    """

    tcode: int
    fields: Mapping[str, int] = field(default_factory=dict[str, int])
    src: int = 0
    tstamp: int | None = None
    address_bits: int = 0
    offset: int = 0

    @property
    def is_sync(self) -> bool:
        """Diz se a mensagem traz o motivo da sincronização.

        Returns
        -------
        bool
            Verdadeiro para as mensagens com o campo SYNC.
        """
        return "sync" in self.fields

    @property
    def name(self) -> str:
        """Nome da mensagem.

        Returns
        -------
        str
            O nome do código, ou o número quando ele é desconhecido.
        """
        if self.tcode in Tcode:
            return Tcode(self.tcode).name
        return f"TCODE_{self.tcode}"


def _read_field(reader: FieldReader, width: int | None) -> tuple[int, int]:
    if width is None:
        return reader.variable()
    value = reader.fixed(width)
    return value, width


def parse_message(frame: Frame, src_bits: int = 0) -> Message:
    """Decodifica os campos de uma mensagem.

    Parameters
    ----------
    frame : Frame
        Mensagem separada do fluxo.
    src_bits : int, optional
        Largura do campo SRC, por padrão 0.

    Returns
    -------
    Message
        Mensagem com os campos; um código desconhecido vem sem campos.
    """
    reader = FieldReader(frame)
    tcode = reader.fixed(_TCODE_BITS)
    src = reader.fixed(src_bits) if src_bits else 0
    if tcode not in Tcode:
        return Message(tcode, src=src, offset=frame.offset)
    layout = _LAYOUTS[Tcode(tcode)]
    values: dict[str, int] = {}
    address_bits = 0
    for name, width in layout:
        values[name], size = _read_field(reader, width)
        if name in {"faddr", "uaddr"}:
            address_bits = size
    conditional = _CONDITIONAL.get(Tcode(tcode))
    if conditional and values[conditional[0]] == conditional[1]:
        values[conditional[2]] = reader.variable()[0]
    tstamp = reader.variable()[0] if reader.more() else None
    return Message(tcode, values, src, tstamp, address_bits, frame.offset)


def parse_stream(
    data: bytes, src_bits: int = 0, wrapped: bool = False
) -> Iterator[Message]:
    """Decodifica todas as mensagens de um fluxo.

    Parameters
    ----------
    data : bytes
        Fluxo capturado.
    src_bits : int, optional
        Largura do campo SRC, por padrão 0.
    wrapped : bool, optional
        O fluxo começa no meio de uma mensagem.

    Returns
    -------
    Iterator[Message]
        Mensagens na ordem do fluxo.
    """
    for frame in split_frames(data, wrapped):
        yield parse_message(frame, src_bits)


def _layout_of(message: Message) -> _Layout:
    """Os campos que a mensagem transmite, com os condicionais.

    Returns
    -------
    _Layout
        Nome e largura de cada campo.
    """
    tcode = Tcode(message.tcode)
    conditional = _CONDITIONAL.get(tcode)
    if conditional and message.fields[conditional[0]] == conditional[1]:
        return (*_LAYOUTS[tcode], (conditional[2], None))
    return _LAYOUTS[tcode]


def build_message(message: Message, src_bits: int = 0) -> bytes:
    """Codifica uma mensagem.

    Parameters
    ----------
    message : Message
        Mensagem com os campos do seu código.
    src_bits : int, optional
        Largura do campo SRC, por padrão 0.

    Returns
    -------
    bytes
        Bytes com MDO e MSEO.
    """
    writer = FrameWriter()
    writer.fixed(message.tcode, _TCODE_BITS)
    writer.fixed(message.src, src_bits)
    for name, width in _layout_of(message):
        value = message.fields[name]
        if width is None:
            sized = name in {"faddr", "uaddr"} and message.address_bits
            writer.variable(value, message.address_bits if sized else None)
        else:
            writer.fixed(value, width)
    if message.tstamp is not None:
        writer.variable(message.tstamp)
    return writer.finish()
