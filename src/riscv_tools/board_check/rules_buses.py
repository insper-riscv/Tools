"""As regras dos periféricos externos, V23, V24 e V25."""

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import Finding, error, warning
from riscv_tools.board_inputs import board_view
from riscv_tools.board_ports import Placement, placements
from riscv_tools.board_schema import expand_group

# Os pares de dados do TMDS: azul, verde e vermelho.
TMDS_DATA_PAIRS = 3


def placed(ctx: Context) -> list[Placement]:
    """Põe os periféricos externos da plataforma na placa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Placement
        Um por periférico externo, na ordem do arquivo.
    """
    return placements(ctx.platform, board_view(ctx.board))


def used_signals(ctx: Context) -> tuple[list[str], list[str]]:
    """Lista os sinais da placa que os periféricos externos usam.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    tuple of (list of str, list of str)
        Os sinais do arquivo de pinos e os prefixos (`VGA_`, para o
        vídeo), para a regra dos pinos inferidos.
    """
    names: list[str] = []
    prefixes: list[str] = []
    for place in placed(ctx):
        if place.pins is None:
            continue
        if place.kind.role == "video":
            prefixes.append(f"{place.pins['video']}_")
            continue
        names += [
            n for spec in place.pins.values() for n in expand_group(spec)
        ]
    return names, prefixes


def _missing(place: Placement, board: str) -> Finding:
    """Escreve o achado de um periférico que a placa não atende.

    Parameters
    ----------
    place : Placement
        O periférico, com o motivo.
    board : str
        O nome da placa.

    Returns
    -------
    Finding
        O erro (V23) de um periférico obrigatório, ou o aviso de que o
        periférico é omitido.
    """
    where = (
        f"peripheral {place.name} (kind {place.kind.name}) on board '{board}'"
    )
    if place.need == "required":
        return error("V23", f"{where}: {place.reason}")
    return warning(
        "V23", f"{where}: {place.reason}; the peripheral is omitted"
    )


def _pin_findings(place: Placement) -> list[Finding]:
    """Confere os pinos que um periférico pede além do papel (V24)."""
    wired = place.pins or {}
    found: list[Finding] = []
    variant = place.variant
    needed = [
        pin.name
        for pin in (variant.pins if variant else ())
        if pin.required and pin.name not in wired
    ]
    if variant and needed:
        found.append(
            error(
                "V24",
                f"peripheral {place.name}: {variant.entity} needs the "
                f"pins {needed}, which the board role does not wire",
            )
        )
    if (
        place.kind.name == "adxl345"
        and place.item.get("three_wire") is False
        and "miso" not in wired
    ):
        found.append(
            error(
                "V24",
                f"peripheral {place.name}: three_wire false needs the "
                "pin miso, which the board role does not wire",
            )
        )
    found += _lane_findings(place, wired)
    found += _tmds_findings(place, wired)
    return found


def _tmds_findings(place: Placement, wired: dict[str, str]) -> list[Finding]:
    """Confere se o pino `tmds` tem os três pares de dados (V24)."""
    if place.kind.name != "hdmi_tmds" or "tmds" not in wired:
        return []
    width = len(expand_group(wired["tmds"]))
    if width == TMDS_DATA_PAIRS:
        return []
    return [
        error(
            "V24",
            f"peripheral {place.name}: the board pin tmds has {width} "
            f"pairs, and hdmi_tmds_tx has {TMDS_DATA_PAIRS} data pairs",
        )
    ]


def _lane_findings(place: Placement, wired: dict[str, str]) -> list[Finding]:
    """Confere se `lanes` da câmera é a largura do pino `d`."""
    if place.kind.name != "mipi" or "d" not in wired:
        return []
    width = len(expand_group(wired["d"]))
    lanes = int(place.item.get("lanes", width))
    if lanes == width:
        return []
    return [
        error(
            "V24",
            f"peripheral {place.name}: lanes {lanes} differs from the "
            f"{width} lanes of the board pin d",
        )
    ]


def _signals_of(place: Placement) -> set[str]:
    """Lista os sinais da placa que um periférico posto liga."""
    return {
        signal
        for spec in (place.pins or {}).values()
        for signal in expand_group(spec)
    }


def _shared_signals(places: list[Placement]) -> list[Finding]:
    """Acha um sinal da placa que dois periféricos ligam (V25).

    Duas entidades que acionam um mesmo pino (o par I2C da EEPROM e do
    ADXL345 na DE0-Nano) criariam duas portas de mesmo nome no topo e
    dois drivers na linha, então a plataforma fica com uma só.
    """
    owners: dict[str, list[str]] = {}
    for place in places:
        for signal in _signals_of(place):
            owners.setdefault(signal, []).append(place.name)
    return [
        error(
            "V25",
            f"signal {signal} is wired by the peripherals "
            f"{names}; one board pin takes only one of them",
        )
        for signal, names in owners.items()
        if len(names) > 1
    ]


def rule_buses(ctx: Context) -> list[Finding]:
    """Confere os periféricos externos contra a placa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        V23 quando a placa não tem o papel (ou a cópia, ou o chip) que
        um periférico usa, um erro para um periférico obrigatório e um
        aviso para um opcional; V24 para um pino que a entidade exige e
        a placa não liga; V25 para um sinal que dois periféricos ligam.
        Vazio sem periféricos externos.
    """
    found: list[Finding] = []
    places = placed(ctx)
    for place in places:
        if place.pins is None:
            found.append(_missing(place, ctx.board.board))
        else:
            found += _pin_findings(place)
    return found + _shared_signals(places)
