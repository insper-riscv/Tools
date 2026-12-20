"""As regras dos `pins` de um periférico, V26, V27 e V28."""

from collections.abc import Iterator

from riscv_tools.board_check.context import BOARD_KEY, Context
from riscv_tools.board_check.findings import Finding, error, warning
from riscv_tools.board_check.rules_buses import placed
from riscv_tools.board_ports import Placement, signal_problems
from riscv_tools.board_ports.blocks import missing_block_roles
from riscv_tools.board_schema import (
    Pin,
    bracketed,
    expand_group,
    pin_uses,
    role_signals,
)
from riscv_tools.memory_map.board_gpio import board_gpio_list
from riscv_tools.memory_map.groups import expand

_GPIO = "gpio"


def _io_users(ctx: Context) -> Iterator[tuple[str, list[str]]]:
    """Lista os sinais dos papéis que a plataforma pede.

    Um papel vem do `io` ou de um bloco que o traz sem listá-lo. O papel
    de expansão `gpio` fica de fora, porque a porta dele cede os pinos
    que um periférico toma.
    """
    asked = {role: f"io.{role}" for role in ctx.fields.io}
    for role, block in missing_block_roles(ctx.platform, set(asked)).items():
        asked[role] = f"the block {block}"
    for role, user in asked.items():
        if role in ctx.board.io and role != _GPIO:
            yield user, role_signals(ctx.board.io[role])


def _block_users(ctx: Context) -> Iterator[tuple[str, list[str]]]:
    """Lista os pinos dos grupos dos blocos GPIO de expansão."""
    role = ctx.board.io.get(_GPIO)
    if role is None:
        return
    signals = role_signals(role)
    for item in board_gpio_list(ctx.platform):
        groups = expand(item.get("groups"), len(signals))
        yield (
            f"the GPIO block {item['name']}",
            [signals[n] for g in groups for n in g if 0 <= n < len(signals)],
        )


def _memory_users(ctx: Context) -> Iterator[tuple[str, list[str]]]:
    """Lista os sinais das memórias e do vídeo em uso."""
    prefixes: list[tuple[str, str]] = []
    for use in ctx.used_devices().values():
        memory = ctx.board.memories.get(BOARD_KEY[str(use.device)])
        if memory is not None:
            owner = f"the {use.device}"
            prefixes += [(f"{p}_", owner) for p in memory.signals]
    video = ctx.board.video
    if video and any(p.kind.role == "video" for p in placed(ctx)):
        prefixes.append((f"{video.signals}_", "the video output"))
    names = [pin.name for pin in ctx.pins or []]
    for start, user in prefixes:
        yield user, [name for name in names if name.startswith(start)]


def _board_users(ctx: Context) -> Iterator[tuple[str, list[str]]]:
    """Lista os sinais que o resto do topo usa, por quem os usa."""
    clocks = ctx.board.clocks
    yield (
        "the reference clock",
        [c.signal for c in clocks.inputs if c.name == clocks.reference],
    )
    yield "the reset", expand_group(clocks.reset_signal)
    if ctx.fields.console == "pins":
        yield "the console", list(ctx.board.console.uart)
    yield from _io_users(ctx)
    yield from _block_users(ctx)
    yield from _memory_users(ctx)


def _taken(ctx: Context, location: dict[str, str]) -> dict[str, str]:
    """Dá quem usa cada pino, antes dos periféricos."""
    # A placa e o `pins.yaml` podem escrever o bit nas duas grafias.
    by_bits = {bracketed(name): number for name, number in location.items()}
    found: dict[str, str] = {}
    for owner, signals in _board_users(ctx):
        for signal in signals:
            number = by_bits.get(bracketed(signal))
            if number is not None:
                found.setdefault(number, owner)
    return found


def pin_owners(ctx: Context, location: dict[str, str]) -> dict[str, str]:
    """Diz quem usa cada pino do dispositivo na plataforma.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.
    location : dict of {str: str}
        O pino do dispositivo de cada sinal do arquivo de pinos.

    Returns
    -------
    dict of {str: str}
        O usuário de cada pino, primeiro os papéis da placa e depois os
        periféricos externos.
    """
    found = _taken(ctx, location)
    for pin, place, _ in _located(placed(ctx), location):
        found.setdefault(pin, f"the peripheral {place.name}")
    return found


def _wired(place: Placement) -> list[str]:
    """Lista os sinais que um periférico liga, fora o vídeo."""
    if place.kind.role == "video":
        return []
    specs = (place.pins or {}).values()
    return [name for spec in specs for name in expand_group(spec)]


def _chosen(place: Placement) -> set[str]:
    """Lista os sinais que os `pins` de um periférico escolheram."""
    return {name for names in place.custom.values() for name in names}


def _clashes(
    ctx: Context, places: list[Placement], pins: list[Pin]
) -> list[Finding]:
    """Acha um pino que um sinal escolhido toma duas vezes (V27)."""
    location = {pin.name: pin.pin for pin in pins}
    taken = _taken(ctx, location)
    found: list[Finding] = []
    for place in places:
        for signal in sorted(_chosen(place)):
            owner = taken.get(location.get(signal, ""))
            if owner is not None:
                found.append(
                    error(
                        "V27",
                        f"peripheral {place.name}: signal {signal} (PIN_"
                        f"{location[signal]}) is already used by {owner}",
                    )
                )
    return found + _between(places, location)


def _located(
    places: list[Placement], location: dict[str, str]
) -> Iterator[tuple[str, Placement, str]]:
    """Lista o pino de cada sinal que um periférico liga."""
    for place in places:
        for signal in _wired(place):
            if signal in location:
                yield location[signal], place, signal


def _between(
    places: list[Placement], location: dict[str, str]
) -> list[Finding]:
    """Acha dois periféricos em dois nomes de um mesmo pino (V27).

    Só quando um deles foi escolhido em `pins`. Dois periféricos num
    mesmo nome de sinal são a regra V25.
    """
    seen: dict[str, tuple[Placement, str]] = {}
    found: list[Finding] = []
    for pin, place, signal in _located(places, location):
        other, name = seen.setdefault(pin, (place, signal))
        if other.name == place.name or signal == name:
            continue
        if signal in _chosen(place) or name in _chosen(other):
            found.append(
                error(
                    "V27",
                    f"peripheral {place.name}: signal {signal} (PIN_{pin}"
                    f") is already used by the peripheral {other.name}",
                )
            )
    return found


def _own(ctx: Context, place: Placement) -> set[str]:
    """Lista os sinais que a placa dá à função de um tipo."""
    found = {
        name
        for copy in ctx.board.buses.get(place.kind.role, ())
        for _, spec in copy.pins
        for name in expand_group(spec)
    }
    if place.kind.name == "uart":
        found |= set(ctx.board.console.uart)
    return found


def _fixed(ctx: Context, places: list[Placement]) -> list[Finding]:
    """Avisa de sinal escolhido que é de componente da placa (V28)."""
    uses = pin_uses(ctx.board, ctx.pins or [])
    chosen = [
        (place, signal)
        for place in places
        for signal in sorted(_chosen(place) - _own(ctx, place))
        if signal in uses
    ]
    return [
        warning(
            "V28",
            f"peripheral {place.name}: signal {signal} is wired on the "
            f"board to {uses[signal].component}",
        )
        for place, signal in chosen
        if uses[signal].component is not None
    ]


def rule_pins(ctx: Context) -> list[Finding]:
    """Confere os sinais que a plataforma escolheu para os periféricos.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        V26 para um sinal que a placa não tem, uma direção que o pino
        não permite ou uma largura errada; V27 para um pino usado duas
        vezes; V28, um aviso, para um pino de componente da placa. Vazio
        sem `pins`.
    """
    places = placed(ctx)
    if ctx.pins is None or not any(p.custom for p in places):
        return []
    signals = {pin.name: pin for pin in ctx.pins}
    found = [
        error("V26", text)
        for place in places
        for text in signal_problems(place, signals)
    ]
    return found + _clashes(ctx, places, ctx.pins) + _fixed(ctx, places)
