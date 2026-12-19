"""Os pacotes de instrução (`te_inst`) da E-Trace 2.1."""

from typing import NamedTuple

from riscv_tools.etrace.fields import Fields
from riscv_tools.etrace.parameters import EncoderParameters

# `qual_status` do pacote de apoio.
NO_CHANGE = 0
ENDED_REPORTED = 1
TRACE_LOST = 2
ENDED_NOT_REPORTED = 3
# Largura do `branch_map` conforme o número de desvios.
_MAP_WIDTHS = ((1, 1), (3, 3), (7, 7), (15, 15), (31, 31))
_IRETS_BITS = 8
_BRANCH_COUNT_BITS = 32
_SYNC_FORMAT = 3
_ADDRESS_FORMAT = 2
_SUPPORT_SUBFORMAT = 3
_CONTEXT_SUBFORMAT = 2
MAP_BRANCHES = 31


class DataModes(NamedTuple):
    """Os modos do trace de dados do pacote de apoio padrão.

    Parameters
    ----------
    mmacas : bool
        `mmacas_ext`: cabeçalho da extensão de acessos múltiplos e
        *compare-and-swap*; sem ela, o da versão 2.0.
    no_address : bool
        `noaddr`.
    no_data : bool
        `nodata`.
    full_daddress : bool
        `full_daddress`.
    full_data : bool
        `full_data`.
    """

    mmacas: bool
    no_address: bool
    no_data: bool
    full_daddress: bool
    full_data: bool


class Support(NamedTuple):
    """Formato 3, subformato 3.

    Parameters
    ----------
    enabled : bool
        Codificador de instruções ligado.
    status : int
        `qual_status`.
    parameters : EncoderParameters
        Os parâmetros depois de aplicar o pacote.
    data_lost : bool
        Pacotes de dados perdidos.
    data : DataModes or None
        Modos dos dados; o pacote do modelo de referência não os tem.
    """

    enabled: bool
    status: int
    parameters: EncoderParameters
    data_lost: bool = False
    data: DataModes | None = None


class Synchronization(NamedTuple):
    """Formato 3, subformatos 0, 1 e 2.

    Parameters
    ----------
    subformat : int
        0 início, 1 trap, 2 contexto.
    branch : int
        0 quando o endereço é de um desvio tomado.
    privilege : int
        Privilégio.
    time : int or None
        Tempo.
    context : int
        Contexto.
    cause : int
        `ecause`.
    interrupt : bool
        Interrupção.
    handler : bool
        `thaddr`: o endereço é o do tratador.
    address : int or None
        Endereço inteiro; `None` quando omitido.
    value : int
        `tval`.
    """

    subformat: int
    branch: int = 1
    privilege: int = 0
    time: int | None = None
    context: int = 0
    cause: int = 0
    interrupt: bool = False
    handler: bool = False
    address: int | None = None
    value: int = 0


class Report(NamedTuple):
    """Formatos 0, 1 e 2.

    Parameters
    ----------
    address : int or None
        Campo de endereço, ainda sem o deslocamento.
    cache_index : int or None
        Índice no cache de destinos.
    branches : int or None
        Desvios do mapa; 0 é um mapa cheio sem endereço.
    branch_map : int
        Bit 0 é o desvio mais antigo; 0 é tomado.
    predicted_count : int or None
        `branch_count`, os acertos do preditor menos 31.
    branch_format : int
        `branch_fmt`.
    notify : bool
        O endereço foi pedido por um gatilho.
    updiscon : bool
        Um formato 3 vem em seguida depois de um salto não inferível.
    irreport : bool
        `irets` vale.
    irets : int
        Retornos implícitos desde o último desvio ou pacote.
    """

    address: int | None = None
    cache_index: int | None = None
    branches: int | None = None
    branch_map: int = 0
    predicted_count: int | None = None
    branch_format: int = 0
    notify: bool = False
    updiscon: bool = False
    irreport: bool = False
    irets: int = 0


Instruction = Support | Synchronization | Report


def _map_width(branches: int) -> int:
    """Dá a largura do `branch_map`."""
    return next(width for top, width in _MAP_WIDTHS if branches <= top)


def _standard_options(
    fields: Fields, found: EncoderParameters
) -> EncoderParameters:
    """Lê os modos e tamanhos do pacote de apoio padrão."""
    flags = [bool(fields.take(1)) for _ in range(8)]
    return found._replace(
        sequential_jump=flags[0],
        implicit_return=flags[1],
        branch_prediction=flags[2],
        jump_target_cache=flags[3],
        implicit_exception=flags[4],
        full_address=flags[5],
        resync_disabled=flags[6],
        iret_extension=flags[7],
        time_width=16 * fields.take(3),
        f0s_width=fields.take(2),
        return_stack_size=fields.take(3),
        call_counter_size=fields.take(4),
        bpred_size=fields.take(3),
        cache_size=fields.take(3),
    )


def _support(fields: Fields, found: EncoderParameters) -> Support:
    """Lê um pacote de apoio, padrão ou o do modelo de referência."""
    enabled = bool(fields.take(1))
    if found.reference_support:
        fields.take(1)
        status = fields.take(2)
        flags = [bool(fields.take(1)) for _ in range(5)]
        found = found._replace(
            implicit_return=flags[0],
            implicit_exception=flags[1],
            full_address=flags[2],
            jump_target_cache=flags[3],
            branch_prediction=flags[4],
        )
        return Support(enabled, status, found)
    fields.take(2)
    status = fields.take(2)
    found = _standard_options(fields, found)
    fields.take(1)
    lost = bool(fields.take(1))
    data = DataModes(*(bool(fields.take(1)) for _ in range(5)))
    return Support(enabled, status, found, lost, data)


def _trap(
    fields: Fields, found: EncoderParameters, packet: Synchronization
) -> Synchronization:
    """Completa um pacote de trap."""
    cause = fields.take(found.ecause_width)
    interrupt = bool(fields.take(1))
    handler = bool(fields.take(1))
    address = None
    if not (found.implicit_exception and handler):
        address = fields.take(found.address_width - found.address_lsb)
    value = 0 if interrupt else fields.take(found.address_width)
    return packet._replace(
        cause=cause,
        interrupt=interrupt,
        handler=handler,
        address=address,
        value=value,
    )


def _synchronization(
    fields: Fields, found: EncoderParameters, subformat: int
) -> Synchronization:
    """Lê um formato 3 de subformato 0, 1 ou 2."""
    branch = 1 if subformat == _CONTEXT_SUBFORMAT else fields.take(1)
    privilege = fields.take(found.privilege_width)
    time = fields.take(found.time_width) if found.time_width else None
    context = fields.take(found.context_width)
    packet = Synchronization(subformat, branch, privilege, time, context)
    if subformat == 1:
        return _trap(fields, found, packet)
    if subformat == 0:
        width = found.address_width - found.address_lsb
        return packet._replace(address=fields.take(width))
    return packet


def _tail(
    fields: Fields, found: EncoderParameters, packet: Report, previous: int
) -> Report:
    """Lê `irreport` e a contagem de retornos.

    Cada bit vale em relação ao anterior na carga.
    """
    report = fields.take(1)
    irreport = report != previous
    count = 0
    if irreport and found.implicit_return and not found.iret_extension:
        raise ValueError("irdepth of E-Trace 2.0 is not supported")
    if found.iret_extension:
        count = fields.take(_IRETS_BITS)
    return packet._replace(irreport=irreport, irets=count if irreport else 0)


def _address(
    fields: Fields, found: EncoderParameters, packet: Report
) -> Report:
    """Lê o endereço e os bits que o seguem."""
    width = found.address_width - found.address_lsb
    address = fields.take(width)
    notify = fields.take(1)
    updiscon = fields.take(1)
    packet = packet._replace(
        address=address,
        notify=notify != address >> (width - 1),
        updiscon=updiscon != notify,
    )
    return _tail(fields, found, packet, updiscon)


def _branch_map(fields: Fields, found: EncoderParameters) -> Report:
    """Lê um formato 1."""
    branches = fields.take(5)
    if not branches:
        return Report(branches=0, branch_map=fields.take(MAP_BRANCHES))
    packet = Report(
        branches=branches, branch_map=fields.take(_map_width(branches))
    )
    return _address(fields, found, packet)


def _cache_index(fields: Fields, found: EncoderParameters) -> Report:
    """Lê um formato 0 com índice do cache de destinos."""
    index = fields.take(found.cache_size)
    branches = fields.take(5)
    branch_map = 0
    previous = branches >> 4
    if branches:
        width = _map_width(branches)
        branch_map = fields.take(width)
        previous = branch_map >> (width - 1)
    packet = Report(
        cache_index=index,
        branches=branches or None,
        branch_map=branch_map,
    )
    return _tail(fields, found, packet, previous)


def _extension(fields: Fields, found: EncoderParameters) -> Report:
    """Lê um formato 0."""
    if found.f0s_width:
        subformat = fields.take(found.f0s_width)
    else:
        subformat = 0 if found.branch_prediction else 1
    if subformat == 1:
        return _cache_index(fields, found)
    count = fields.take(_BRANCH_COUNT_BITS)
    branch_format = fields.take(2)
    packet = Report(predicted_count=count, branch_format=branch_format)
    if not branch_format:
        return packet
    return _address(fields, found, packet)


def parse(value: int, bits: int, found: EncoderParameters) -> Instruction:
    """Lê um `te_inst`.

    Parameters
    ----------
    value : int
        Os bits da carga.
    bits : int
        Quantos bits.
    found : EncoderParameters
        Os tamanhos e modos em vigor.

    Returns
    -------
    Support or Synchronization or Report
        O pacote.
    """
    fields = Fields(value, bits)
    packet_format = fields.take(2)
    if packet_format == _SYNC_FORMAT:
        subformat = fields.take(2)
        if subformat == _SUPPORT_SUBFORMAT:
            return _support(fields, found)
        return _synchronization(fields, found, subformat)
    if packet_format == _ADDRESS_FORMAT:
        return _address(fields, found, Report())
    if packet_format == 1:
        return _branch_map(fields, found)
    return _extension(fields, found)
