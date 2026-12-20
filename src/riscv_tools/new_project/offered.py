"""Os periféricos que uma placa oferece a um projeto novo, por nome.

Os nomes, os blocos e as bases vêm do alvo da `Platform`; o que depende
da placa é se ela tem os pinos e quais campos decorrem deles.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import yaml

from riscv_tools.board_schema import Board, BusInstance
from riscv_tools.new_project.target_data import PeripheralDefault, Target

_HEX_FIELDS = ("base",)


@dataclass(frozen=True)
class Offer:
    """Um bloco de `peripherals` que uma placa pode ter.

    Parameters
    ----------
    key : str
        O nome do bloco no arquivo da plataforma.
    block : dict of {str: Any}
        Os campos do bloco.
    signals : tuple of str
        Os sinais da placa que o bloco usa.
    """

    key: str
    block: dict[str, Any]
    signals: tuple[str, ...] = ()


def board_fields(role: str, bus: BusInstance) -> dict[str, Any]:
    """Dá os campos de um bloco de barramento que a placa decide.

    Parameters
    ----------
    role : str
        O papel de `buses`.
    bus : BusInstance
        Os pinos da cópia do papel.

    Returns
    -------
    dict of {str: Any}
        Os campos que decorrem dos pinos.
    """
    fixed: dict[str, dict[str, Any]] = {
        "adc": {"chip": bus.chip},
        "adxl345": {"three_wire": bus.signal("miso") is None},
    }
    if role in fixed:
        return fixed[role]
    if role == "eth" and bus.signal("tx_clk") is None:
        return {"mode": "rgmii"}
    if role == "serial" and bus.signal("cts") is not None:
        return {"opt_flow_control": True}
    return {}


def _pin_fields(entry: PeripheralDefault, bus: BusInstance) -> dict[str, Any]:
    """Dá os campos extras de um bloco de um papel de `buses`."""
    if entry.bus == "ps2":
        return {"device": "mouse" if entry.copy else "keyboard"}
    return board_fields(entry.bus, bus)


def _on_bus(entry: PeripheralDefault, board: Board) -> Offer | None:
    """Dá a oferta de um bloco de um papel de `buses`, se couber."""
    copies = board.buses.get(entry.bus, ())
    if len(copies) <= entry.copy:
        return None
    bus = copies[entry.copy]
    return Offer(
        entry.key,
        {**entry.block, **_pin_fields(entry, bus)},
        tuple(signal for _, signal in bus.pins),
    )


def _signals(entry: PeripheralDefault, board: Board) -> tuple[str, ...] | None:
    """Dá os sinais que um bloco de `io` ou de vídeo ocupa.

    Returns
    -------
    tuple of str or None
        Vazia para um bloco que não precisa de pinos; None quando falta
        na placa o que o bloco precisa.
    """
    if entry.io:
        role = board.io.get(entry.io)
        return None if role is None else role.all_groups
    if not entry.output:
        return ()
    video = board.video
    if video is None or video.kind != entry.output:
        return None
    return (video.signals,)


def _on_board(entry: PeripheralDefault, board: Board | None) -> Offer | None:
    """Dá a oferta de um bloco do alvo numa placa.

    Parameters
    ----------
    entry : PeripheralDefault
        O bloco do alvo.
    board : Board or None
        A placa; None num alvo sem placa.

    Returns
    -------
    Offer or None
        None quando falta na placa o que o bloco precisa.
    """
    if board is None:
        needs = entry.io or entry.bus or entry.output
        return None if needs else Offer(entry.key, dict(entry.block))
    if entry.bus:
        return _on_bus(entry, board)
    signals = _signals(entry, board)
    if signals is None:
        return None
    return Offer(entry.key, dict(entry.block), signals)


# Nomes recusados de `--peripherals` e o nome que cada um tem.
_RENAMED = {"ledr": "leds", "sw": "switches", "key": "keys", "hex": "display"}


def offered(board: Board | None, target: Target) -> dict[str, Offer]:
    """Lista os periféricos que a plataforma de uma placa pode pedir.

    Parameters
    ----------
    board : Board or None
        A placa; None num alvo sem placa.
    target : Target
        Os padrões do alvo.

    Returns
    -------
    dict of {str: Offer}
        Os blocos pelo nome que o `--peripherals` aceita.
    """
    found = {
        name: _on_board(entry, board)
        for name, entry in target.peripherals.items()
    }
    return {name: offer for name, offer in found.items() if offer is not None}


def parse_peripherals(text: str) -> tuple[str, ...]:
    """Lê o valor de `--peripherals`.

    Parameters
    ----------
    text : str
        Os nomes, separados por vírgulas.

    Returns
    -------
    tuple of str
        Os nomes em minúsculas, na ordem escrita; se a placa oferece
        cada um é conferido depois.

    Raises
    ------
    ValueError
        Se um nome estiver repetido.
    """
    names = tuple(n.strip().lower() for n in text.split(",") if n.strip())
    if len(set(names)) != len(names):
        raise ValueError("a peripheral is listed twice")
    return names


def check_offered(
    names: Iterable[str], offers: dict[str, Offer], what: str
) -> None:
    """Recusa um periférico que não é oferecido.

    Parameters
    ----------
    names : iterable of str
        Os nomes pedidos.
    offers : dict of {str: Offer}
        O que é oferecido.
    what : str
        A placa ou o alvo, para a mensagem.

    Raises
    ------
    ValueError
        Com o primeiro nome desconhecido e o que é oferecido.
    """
    unknown = [name for name in names if name not in offers]
    if unknown and unknown[0] in _RENAMED:
        raise ValueError(
            f"--peripherals: {unknown[0]!r} is called {_RENAMED[unknown[0]]!r}"
        )
    if unknown:
        raise ValueError(
            f"{what} has no peripheral {unknown[0]!r}; it offers: "
            f"{', '.join(offers)}"
        )


def json_block(block: dict[str, Any]) -> dict[str, Any]:
    """Escreve os valores de um bloco como o arquivo os mostra.

    Parameters
    ----------
    block : dict of {str: Any}
        O bloco.

    Returns
    -------
    dict of {str: Any}
        Os mesmos campos, com os endereços como textos `0x`.
    """
    return {
        name: f"0x{value:08X}" if name in _HEX_FIELDS else value
        for name, value in block.items()
    }


def _value(value: Any) -> str:
    """Escreve um valor de um bloco em YAML."""
    text = yaml.safe_dump(value, default_flow_style=True, width=1000)
    return text.removesuffix("\n...\n").strip()


def block_text(names: Iterable[str], offers: dict[str, Offer]) -> str:
    """Escreve o bloco `peripherals` do arquivo da plataforma.

    Parameters
    ----------
    names : iterable of str
        Os nomes dos blocos; nenhum nome dá `peripherals: {}`.
    offers : dict of {str: Offer}
        O que é oferecido.

    Returns
    -------
    str
        O bloco, terminado por quebra de linha, na ordem dos nomes (que
        é a ordem dos índices).
    """
    entries = [offers[name] for name in names]
    if not entries:
        return "peripherals: {}\n"
    lines = ["peripherals:"]
    for entry in entries:
        lines.append(f"  {entry.key}:")
        lines += [
            f"    {name}: "
            + (f"0x{value:08X}" if name in _HEX_FIELDS else _value(value))
            for name, value in entry.block.items()
        ]
    return "\n".join(lines) + "\n"
