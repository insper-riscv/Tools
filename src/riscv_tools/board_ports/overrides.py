"""Confere os sinais que o `pins` de um periférico externo escolhe.

O `board_ports` e o `board_check` usam as mesmas mensagens: o sinal que
a placa não tem, a direção que o pino físico não permite, a largura
diferente da da entidade e o pino obrigatório sem sinal.
"""

from collections.abc import Mapping
from typing import Protocol

from riscv_tools.board_ports.placement import Placement
from riscv_tools.memory_map.kinds import BusPin

# Direções do `pins.yaml` que servem a cada direção de um pino do papel.
ACCEPTED = {
    "out": ("out", "inout"),
    "in": ("in", "inout"),
    "inout": ("inout",),
}


class Signal(Protocol):
    """O que a conferência lê de um sinal do `pins.yaml`."""

    @property
    def direction(self) -> str:
        """`in`, `out` ou `inout`."""
        ...


def _direction_problems(
    where: str,
    pin: BusPin,
    names: tuple[str, ...],
    signals: Mapping[str, Signal],
) -> list[str]:
    """Confere a existência e a direção dos sinais de um pino."""
    found: list[str] = []
    for name in names:
        signal = signals.get(name)
        if signal is None:
            found.append(f"{where}: pins.yaml has no signal {name!r}")
        elif signal.direction not in ACCEPTED[pin.direction]:
            found.append(
                f"{where} is {pin.direction} and the board signal {name} "
                f"is {signal.direction} only"
            )
    return found


def signal_problems(
    place: Placement, signals: Mapping[str, Signal]
) -> list[str]:
    """Confere os sinais escolhidos de um periférico.

    Parameters
    ----------
    place : Placement
        O periférico.
    signals : Mapping of {str: Signal}
        Os sinais do `pins.yaml` por nome.

    Returns
    -------
    list of str
        Uma mensagem por sinal inexistente, por direção incompatível,
        por largura errada e por sinal repetido no periférico.
    """
    known = {p.name: p for p in place.variant.pins} if place.variant else {}
    found: list[str] = []
    used: list[str] = []
    for pin_name, names in place.custom.items():
        pin = known.get(pin_name)
        if pin is None:
            continue
        where = f"peripheral {place.name}: pin {pin_name}"
        found += _direction_problems(where, pin, names, signals)
        if pin.width and len(names) != pin.width:
            found.append(
                f"{where} has {pin.width} bit(s) and {len(names)} "
                "signal(s) were given"
            )
        used += names
    repeated = sorted({name for name in used if used.count(name) > 1})
    return found + [
        f"peripheral {place.name}: signal {name} is chosen twice"
        for name in repeated
    ]


def missing_problems(place: Placement) -> list[str]:
    """Aponta o pino obrigatório que nem o `pins` nem a placa dão.

    Parameters
    ----------
    place : Placement
        O periférico.

    Returns
    -------
    list of str
        Uma mensagem; vazio sem `pins`, caso em que a regra V24 do
        `board_check` já responde pela placa.
    """
    if not place.custom or place.variant is None:
        return []
    wired = place.pins or {}
    missing = [
        p.name
        for p in place.variant.pins
        if p.required and p.name not in wired
    ]
    if not missing:
        return []
    return [
        f"peripheral {place.name}: the pins {missing} have no signal; the "
        "board gives none, so write them in `pins`"
    ]
