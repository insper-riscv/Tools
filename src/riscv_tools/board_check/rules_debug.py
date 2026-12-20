"""As regras dos pinos de depuração e de trace, V30 a V35.

A plataforma diz o que precisa em `core.parameters` (`DBG_JTAG`,
`DBG_TRACE_SINK`, `DBG_TRACE_PIB_WIDTH`, `DBG_TRACE_CONNECTOR`) e onde
cada sinal vai em `debug_pins`; a placa diz que cabeçalhos recebem cada
conector.
"""

from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import Finding, error
from riscv_tools.board_check.rules_pins import pin_owners
from riscv_tools.board_schema import (
    Pin,
    bracketed,
    expand_group,
    parse_debug_pins,
)
from riscv_tools.memory_map.core_profile import CORE_PARAMETERS

_JTAG_VALUES = ("NONE", "PINS", "VIRTUAL")
_JTAG_NEEDED = ("jtag.tck", "jtag.tms", "jtag.tdi", "jtag.tdo")
_INPUTS = ("jtag.tck", "jtag.tms", "jtag.tdi", "jtag.trst_n")
_OUTPUTS = ("jtag.tdo", "trace.clk", "trace.data")


@dataclass(frozen=True)
class _Debug:
    """O que a plataforma pede dos pinos de depuração e de trace."""

    jtag: str
    sink: str
    width: int
    connector: str
    signals: dict[str, tuple[str, ...]]

    def names(self, prefix: str = "") -> list[str]:
        """Lista os sinais das chaves que começam pelo prefixo."""
        return [
            name
            for key, names in self.signals.items()
            if key.startswith(prefix)
            for name in names
        ]


def _debug(
    platform: dict[str, Any], signals: dict[str, tuple[str, ...]]
) -> _Debug:
    """Lê os parâmetros da plataforma, com o padrão de cada um."""
    chosen = cast("dict[str, str]", platform.get(CORE_PARAMETERS) or {})
    return _Debug(
        chosen.get("DBG_JTAG", "NONE"),
        chosen.get("DBG_TRACE_SINK", "RAM"),
        int(chosen.get("DBG_TRACE_PIB_WIDTH", "0")),
        chosen.get("DBG_TRACE_CONNECTOR", "NONE"),
        signals,
    )


def _connector(ctx: Context, debug: _Debug) -> list[Finding]:
    """V30: a placa não tem cabeçalho para o conector."""
    if debug.connector == "NONE" or debug.connector in ctx.board.connectors:
        return []
    return [
        error(
            "V30",
            f"DBG_TRACE_CONNECTOR {debug.connector} but board "
            f"'{ctx.board.board}' declares no header for it",
        )
    ]


def _jtag_wanted(debug: _Debug) -> list[str]:
    """V31 do JTAG, com os sinais que faltam ou sobram."""
    if debug.jtag not in _JTAG_VALUES:
        return [f"DBG_JTAG must be one of {', '.join(_JTAG_VALUES)}"]
    if debug.jtag != "PINS":
        unused = [key for key in debug.signals if key.startswith("jtag.")]
        return [f"{key} is only used with DBG_JTAG PINS" for key in unused]
    return [
        f"DBG_JTAG PINS needs debug_pins.{key}"
        for key in _JTAG_NEEDED
        if key not in debug.signals
    ]


def _trace_wanted(debug: _Debug) -> list[str]:
    """V31 do trace, com sinais faltando, sobrando ou noutra largura."""
    found: list[str] = []
    if "trace.aux" in debug.signals and debug.connector != "MIPI20":
        found.append("trace.aux is only used with DBG_TRACE_CONNECTOR MIPI20")
    keys = ("trace.clk", "trace.data")
    if debug.sink != "PIB":
        unused = [key for key in keys if key in debug.signals]
        return found + [
            f"{key} is only used with DBG_TRACE_SINK PIB" for key in unused
        ]
    return found + _pib_wanted(debug)


def _pib_wanted(debug: _Debug) -> list[str]:
    """V31 dos pinos do `PIB`, serial (largura 0) ou paralelo."""
    # O modo serial sai num só pino de dados, sem relógio.
    serial = debug.width == 0
    needed = ("trace.data",) if serial else ("trace.clk", "trace.data")
    found = [
        f"DBG_TRACE_SINK PIB needs debug_pins.{key}"
        for key in needed
        if key not in debug.signals
    ]
    if serial and "trace.clk" in debug.signals:
        found.append("trace.clk is not used with the serial mode (width 0)")
    given = len(debug.signals.get("trace.data", ()))
    expected = 1 if serial else debug.width
    if given and given != expected:
        found.append(
            f"trace.data has {given} signal(s) and DBG_TRACE_PIB_WIDTH "
            f"is {debug.width}, which takes {expected}"
        )
    return found


def _direction(key: str, name: str, pin: Pin) -> str | None:
    """Diz por que um sinal da placa não serve à chave, se não serve."""
    needed = "in" if key in _INPUTS else "out" if key in _OUTPUTS else None
    if needed is None or pin.direction in (needed, "inout"):
        return None
    return (
        f"debug_pins.{key} is {needed} and the board signal {name} is "
        f"{pin.direction} only"
    )


def _placed_once(
    key: str,
    names: tuple[str, ...],
    pins: dict[str, Pin],
    taken: dict[str, str],
) -> list[str]:
    """Confere os sinais de uma chave e anota os pinos que ela ocupa."""
    found: list[str] = []
    # Dois nomes do mesmo pino na mesma chave também são repetição.
    for name in names:
        pin = pins.get(bracketed(name))
        if pin is None:
            found.append(f"debug_pins.{key}: pins.yaml has no signal {name!r}")
            continue
        if pin.pin in taken:
            found.append(
                f"debug_pins.{key}: PIN_{pin.pin} is already used by "
                f"debug_pins.{taken[pin.pin]}"
            )
        taken.setdefault(pin.pin, key)
        bad = _direction(key, name, pin)
        if bad:
            found.append(bad)
    return found


def _existence(debug: _Debug, pins: dict[str, Pin]) -> list[Finding]:
    """V32: sinal desconhecido, direção errada e pino repetido."""
    taken: dict[str, str] = {}
    found = [
        text
        for key, names in debug.signals.items()
        for text in _placed_once(key, names, pins, taken)
    ]
    return [error("V32", text) for text in dict.fromkeys(found)]


def _clashes(
    ctx: Context, debug: _Debug, pins: dict[str, Pin]
) -> list[Finding]:
    """V33: pino de depuração que o resto da plataforma já usa."""
    location = {pin.name: pin.pin for pin in ctx.pins or []}
    owners = pin_owners(ctx, location)
    used = [
        (key, name, pins[bracketed(name)].pin)
        for key, names in debug.signals.items()
        for name in names
        if bracketed(name) in pins
    ]
    return [
        error(
            "V33",
            f"debug_pins.{key}: signal {name} (PIN_{number}) is already "
            f"used by {owners[number]}",
        )
        for key, name, number in used
        if number in owners
    ]


def _on_connector(debug: _Debug) -> list[str]:
    """Lista os sinais que passam pelo conector."""
    # O JTAG só é exigido no MIPI20, que o leva nos pinos 2 a 8.
    if debug.connector == "MIPI20":
        return debug.names()
    return debug.names("trace.")


def _header(
    ctx: Context, debug: _Debug, pins: dict[str, Pin]
) -> list[Finding]:
    """V34: um só cabeçalho e uma tensão de referência no conector."""
    headers = ctx.board.connectors.get(debug.connector, ())
    wired = _on_connector(debug)
    if not headers or not wired:
        return []
    names = {bracketed(name): name for name in wired}
    outside = min(
        (
            sorted(set(names) - {bracketed(s) for s in expand_group(group)})
            for group in headers
        ),
        key=len,
    )
    if outside:
        listed = ", ".join(names[name] for name in outside)
        return [
            error(
                "V34",
                f"the {debug.connector} signals must be on one header of the "
                f"connector; outside it: {listed}",
            )
        ]
    levels = sorted({pins[name].io_standard for name in names if name in pins})
    if len(levels) <= 1:
        return []
    return [
        error(
            "V34",
            f"the {debug.connector} has one reference voltage and its signals "
            f"use {', '.join(levels)}",
        )
    ]


def _shared(debug: _Debug) -> list[Finding]:
    """V35: pinos do MIPI20 que tiram bits do trace."""
    if debug.connector != "MIPI20":
        return []
    limits = (
        ("jtag.trst_n", 1, "nTRST shares pin 16 with TRC_DATA[1]"),
        ("trace.aux", 2, "pins 18 and 20 are TRC_DATA[2] and TRC_DATA[3]"),
    )
    return [
        error(
            "V35",
            f"MIPI20 {reason}; with debug_pins.{key}, DBG_TRACE_PIB_WIDTH "
            f"goes up to {limit}",
        )
        for key, limit, reason in limits
        if key in debug.signals and debug.width > limit
    ]


def shared_pin_findings(platform: dict[str, Any]) -> list[Finding]:
    """Confere a V35, que só depende da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        O `platform.yaml` já normalizado.

    Returns
    -------
    list of Finding
        Os pinos do `MIPI20` que a plataforma pede duas vezes.
    """
    signals, _ = parse_debug_pins(platform)
    return _shared(_debug(platform, signals))


def _wiring(ctx: Context, debug: _Debug) -> list[Finding]:
    """Confere os sinais com o arquivo de pinos da placa."""
    if ctx.pins is None:
        return []
    pins = {bracketed(pin.name): pin for pin in ctx.pins}
    return (
        _existence(debug, pins)
        + _clashes(ctx, debug, pins)
        + _header(ctx, debug, pins)
    )


def rule_debug(ctx: Context) -> list[Finding]:
    """Confere os pinos de depuração e de trace da plataforma na placa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        V30 a V35; vazio numa plataforma sem pinos de depuração que não
        pede nenhum.
    """
    signals, problems = parse_debug_pins(ctx.platform)
    debug = _debug(ctx.platform, signals)
    wanted = problems + _jtag_wanted(debug) + _trace_wanted(debug)
    return (
        _connector(ctx, debug)
        + [error("V31", text) for text in wanted]
        + _wiring(ctx, debug)
        + _shared(debug)
    )
