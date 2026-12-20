"""Diz a que cada sinal de uma placa está ligado.

Um sinal de um conector de expansão está livre para um periférico usar,
e os demais pertencem a um componente da placa. As duas respostas vêm do
`board.yaml`. Os conectores são os papéis de `io` marcados como
`bidirectional`, e os componentes são os outros papéis, as memórias, a
saída de vídeo, os barramentos, o console e os clocks.
"""

from collections.abc import Iterator
from dataclasses import dataclass

from riscv_tools.board_schema.model import Board, Pin
from riscv_tools.board_schema.pins import expand_group, role_signals


@dataclass(frozen=True)
class PinUse:
    """A que um sinal do arquivo de pinos está ligado.

    Parameters
    ----------
    header : str or None
        O papel de expansão de `io` que o contém (`gpio`, `hsmc`).
    index : int or None
        O número dele no papel do conector, como os blocos GPIO contam.
    component : str or None
        O componente da placa que é dono dele (`leds`, `serial`,
        `sdram`); None para um sinal de conector ou sem uso.
    """

    header: str | None = None
    index: int | None = None
    component: str | None = None

    @property
    def free(self) -> bool:
        """True para um sinal de um conector de expansão."""
        return self.header is not None


def _headers(board: Board) -> dict[str, tuple[str, int]]:
    """Dá o papel e o número de cada sinal de um conector."""
    return {
        signal: (name, index)
        for name, role in board.io.items()
        if role.bidirectional
        for index, signal in enumerate(role_signals(role))
    }


def _listed(board: Board) -> Iterator[tuple[str, list[str]]]:
    """Lista os componentes que nomeiam os sinais um a um."""
    for name, role in board.io.items():
        if not role.bidirectional:
            yield name, role_signals(role)
    for name, copies in board.buses.items():
        for copy in copies:
            for _, spec in copy.pins:
                yield name, expand_group(spec)
    yield "console", list(board.console.uart)
    yield "clock", [c.signal for c in board.clocks.inputs]
    yield "reset", expand_group(board.clocks.reset_signal)


def _prefixed(board: Board) -> list[tuple[str, str]]:
    """Lista os componentes donos de todos os sinais de um prefixo."""
    found = [
        (f"{prefix}_", name)
        for name, memory in board.memories.items()
        for prefix in memory.signals
    ]
    if board.video is not None:
        found.append((f"{board.video.signals}_", "video"))
    return found


def pin_uses(board: Board, pins: list[Pin]) -> dict[str, PinUse]:
    """Diz a que cada sinal do arquivo de pinos está ligado.

    Parameters
    ----------
    board : Board
        A placa.
    pins : list of Pin
        Os sinais do arquivo de pinos dela.

    Returns
    -------
    dict of {str: PinUse}
        Por nome de sinal, na ordem do arquivo.
    """
    headers = _headers(board)
    owners: dict[str, str] = {}
    for component, signals in _listed(board):
        for signal in signals:
            owners.setdefault(signal, component)
    prefixes = _prefixed(board)
    found: dict[str, PinUse] = {}
    for pin in pins:
        if pin.name in headers:
            found[pin.name] = PinUse(*headers[pin.name])
            continue
        component = owners.get(pin.name) or next(
            (name for start, name in prefixes if pin.name.startswith(start)),
            None,
        )
        found[pin.name] = PinUse(component=component)
    return found
