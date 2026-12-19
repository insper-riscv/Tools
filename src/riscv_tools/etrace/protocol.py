"""A E-Trace atrás do `riscv-tools trace decode`.

Opções (`--option CHAVE=VALOR`): os campos de `EncoderParameters` com
hífens (como `privilege-width` ou `trap-vector`), os do envelope
(`source-bits`, `time-bytes`, `type-bits`, `source`), os do trace de
dados (`data-format-width`, `lrid-width`, `no-address`, `no-data`,
`legacy-data`, `full-daddress`, `full-data`), `jvt` (a base da tabela
de saltos, sem o símbolo `__jvt_base$` no ELF) e `wrapped`. O pacote de
apoio padrão define os modos dos dados, e as opções valem sobre ele.
"""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from riscv_tools.etrace.data import DataDecoder, DataLayout
from riscv_tools.etrace.decoder import Decoder
from riscv_tools.etrace.encapsulation import Framing, Packet, align, packets
from riscv_tools.etrace.parameters import (
    EncoderParameters,
    from_settings,
    override,
)
from riscv_tools.etrace.payload import DataModes, Support, parse
from riscv_tools.trace_common.events import Event, Lost
from riscv_tools.trace_common.program import Program
from riscv_tools.trace_common.settings import TraceSettings

_FRAMING = ("source-bits", "time-bytes", "type-bits")
_DATA = {
    "data-format-width": "format_width",
    "lrid-width": "lrid_width",
    "no-address": "no_address",
    "no-data": "no_data",
    "legacy-data": "legacy",
    "full-daddress": "full_daddress",
    "full-data": "full_data",
}
_DATA_PACKET = 1


def _number(name: str, text: str) -> int:
    """Lê uma opção numérica ou booleana."""
    if text in ("true", "false"):
        return int(text == "true")
    try:
        return int(text, 0)
    except ValueError as error:
        raise ValueError(f"trace option {name}={text}") from error


def _layout(
    program: Program,
    options: Mapping[str, str],
    modes: DataModes | None = None,
) -> DataLayout:
    """Monta o formato do trace de dados."""
    layout = DataLayout(
        address_width=program.xlen,
        data_width=program.xlen,
        xlen=program.xlen,
    )
    if modes is not None:
        layout = layout._replace(
            legacy=not modes.mmacas,
            no_address=modes.no_address,
            no_data=modes.no_data,
            full_daddress=modes.full_daddress,
            full_data=modes.full_data,
        )
    for name, field in _DATA.items():
        if name not in options:
            continue
        number = _number(name, options[name])
        flag = isinstance(getattr(layout, field), bool)
        values: dict[str, Any] = layout._asdict()
        values[field] = bool(number) if flag else number
        layout = DataLayout(**values)
    return layout


def _framing(settings: TraceSettings, options: Mapping[str, str]) -> Framing:
    """Monta os tamanhos do envelope."""
    values = {
        name: _number(name, options[name])
        for name in _FRAMING
        if name in options
    }
    return Framing(
        values.get("source-bits", 0),
        values.get("time-bytes", 0),
        values.get("type-bits", int(settings.data)),
    )


@dataclass(init=False)
class _Session:
    """Os dois decodificadores de um fluxo."""

    instructions: Decoder
    data: DataDecoder
    _layout_of: Callable[[DataModes | None], DataLayout]

    def __init__(
        self,
        program: Program,
        settings: TraceSettings,
        options: Mapping[str, str],
    ) -> None:
        other = (*_FRAMING, *_DATA, "source", "wrapped", "jvt")
        chosen = {k: v for k, v in options.items() if k not in other}

        def adjust(found: EncoderParameters) -> EncoderParameters:
            for name, text in chosen.items():
                found = override(found, name, text)
            return found

        parameters = from_settings(settings, program.xlen)
        self.instructions = Decoder(program, parameters, adjust)
        self._layout_of = lambda modes: _layout(program, options, modes)
        self.data = DataDecoder(self._layout_of(None))

    def feed(self, packet: Packet) -> list[Event]:
        """Entrega um pacote ao decodificador dele."""
        if packet.kind == _DATA_PACKET:
            access = self.data.feed(packet.value, packet.bits)
            return [] if access is None else [access]
        parameters = self.instructions.walker.parameters
        found = parse(packet.value, packet.bits, parameters)
        if isinstance(found, Support):
            self.data.reset()
            if found.data is not None:
                self.data.layout = self._layout_of(found.data)
        return self.instructions.feed(found, packet.time)


def decode(
    data: bytes,
    program: Program,
    settings: TraceSettings,
    options: Mapping[str, str],
) -> Iterator[Event]:
    """Reconstrói a execução de um trace encapsulado.

    Parameters
    ----------
    data : bytes
        O trace como foi gravado.
    program : Program
        O programa que rodou.
    settings : TraceSettings
        O trace da plataforma.
    options : mapping of str to str
        Opções da E-Trace, descritas no módulo.

    Yields
    ------
    Event
        A execução, em ordem.

    Raises
    ------
    ValueError
        Uma opção inválida ou um trace que não casa com o programa.
    """
    if "jvt" in options:
        program.set_jvt(_number("jvt", options["jvt"]))
    session = _Session(program, settings, options)
    framing = _framing(settings, options)
    start = 0
    if options.get("wrapped") == "true":
        start = align(data, framing)
    wanted = _number("source", options.get("source", "0"))
    for number, packet in enumerate(packets(data[start:], framing)):
        if packet.source != wanted:
            continue
        try:
            yield from session.feed(packet)
        except ValueError as error:
            raise ValueError(f"packet {number}: {error}") from error
    skipped = session.instructions.progress.skipped
    if skipped:
        yield Lost(f"{skipped} packets before the first synchronization")
