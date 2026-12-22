"""O modelo e os auxiliares comuns do plano de portas da placa."""

import re
from dataclasses import dataclass, field
from typing import ClassVar

from riscv_tools.board_inputs import BoardInputs, InputError, PinSignal
from riscv_tools.board_schema.delegate import Delegate

_VECTOR = re.compile(r"^(\w+)\[(\d+):(\d+)\]$")


BRACKET = re.compile(r"^(.+)\[(\d+)\]$")


_FLAT = re.compile(r"^(.*[A-Za-z_])(\d+)$")


@dataclass(frozen=True)
class PortLink:
    """O que liga uma porta a outra coisa que não o pino dela.

    Attributes
    ----------
    alias : str
        Expressão VHDL de um bit de outra porta que a porta usa no
        lugar de um pino próprio (o reset em `KEY[0]`); vazio quando a
        porta tem pino.
    owner : str
        O periférico externo dono da porta; vazio nas demais.
    pin : str
        O pino do papel que a porta liga no periférico (`clk`).
    """

    alias: str = ""
    owner: str = ""
    pin: str = ""


@dataclass(frozen=True)
class Port:
    """Uma porta do topo da placa.

    O `alias`, o `owner` e o `pin` ficam em `link`, e cada um também é
    um atributo de leitura da porta (`port.owner` lê `port.link.owner`).

    Attributes
    ----------
    name : str
        Nome da porta, igual ao do sinal (escalar) ou ao radical
        (vetor).
    role : str
        `clock`, `reset`, `leds`, `switches`, `keys`, `display`,
        `uart`, `sdram`, `sram` ou `nor`.
    direction : str
        `in`, `out` ou `inout`.
    signals : tuple of PinSignal
        Um sinal por bit, do bit 0 em diante.
    vector : bool
        Verdadeiro quando a porta é `std_logic_vector`.
    active : str
        Polaridade do papel de E/S, `high` ou `low`.
    link : PortLink
        O alias, o periférico dono e o pino do papel da porta.
    """

    name: str
    role: str
    direction: str
    signals: tuple[PinSignal, ...]
    vector: bool
    active: str = "high"
    link: PortLink = field(default_factory=PortLink)

    alias: ClassVar[Delegate[str]] = Delegate("link")
    owner: ClassVar[Delegate[str]] = Delegate("link")
    pin: ClassVar[Delegate[str]] = Delegate("link")

    @property
    def width(self) -> int:
        """Largura da porta em bits."""
        return len(self.signals)

    @property
    def bit_names(self) -> tuple[str, ...]:
        """Nomes dos bits como o Quartus os enxerga (`LEDR[3]`)."""
        if not self.vector:
            return (self.name,)
        return tuple(f"{self.name}[{i}]" for i in range(self.width))


@dataclass(frozen=True)
class PortPlan:
    """As portas de um topo e os avisos achados ao montá-las.

    Attributes
    ----------
    ports : tuple of Port
        As portas, na ordem do topo.
    warnings : list of str
        Avisos (papel opcional ausente).
    """

    ports: tuple[Port, ...]
    warnings: list[str] = field(default_factory=list[str])


def port_name(signal: str) -> str:
    """Escreve o nome VHDL da porta de um sinal de um bit.

    Parameters
    ----------
    signal : str
        O nome no `pins.yaml` (`CLOCK_50` ou `bMKR_D[12]`).

    Returns
    -------
    str
        O mesmo nome, com o índice entre colchetes trocado por um
        sufixo (`bMKR_D_12`), pois colchetes não são válidos em VHDL.
    """
    return BRACKET.sub(r"\1_\2", signal)


def pin_signal(inputs: BoardInputs, name: str) -> PinSignal:
    """Busca um sinal no `pins.yaml` ou falha com o nome ausente.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    name : str
        Nome do sinal.

    Returns
    -------
    PinSignal
        O sinal.

    Raises
    ------
    InputError
        Se o `pins.yaml` não tem o sinal.
    """
    found = inputs.signals.get(name)
    if found is None:
        raise InputError(
            f"board {inputs.board.get('board')!r}: pins.yaml has no "
            f"signal {name!r}"
        )
    return found


def first(inputs: BoardInputs, names: list[str]) -> PinSignal:
    """Busca o primeiro dos nomes que existe no `pins.yaml`.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    names : list of str
        Grafias possíveis do mesmo sinal.

    Returns
    -------
    PinSignal
        O primeiro sinal achado.

    Raises
    ------
    InputError
        Se nenhuma grafia existe.
    """
    for name in names:
        if name in inputs.signals:
            return inputs.signals[name]
    raise InputError(
        f"board {inputs.board.get('board')!r}: pins.yaml has none of {names}"
    )


def vector_port(
    inputs: BoardInputs, role: str, spec: str, active: str
) -> list[Port]:
    """Monta o vetor de um papel `NOME[hi:lo]` ou o escalar `NOME`.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    role : str
        O papel.
    spec : str
        O grupo do `board.yaml` (`LEDR[9:0]`).
    active : str
        Polaridade do papel.

    Returns
    -------
    list of Port
        Uma porta.
    """
    found = _VECTOR.match(spec)
    if found is None:
        sig = pin_signal(inputs, spec)
        name = port_name(spec)
        return [Port(name, role, sig.direction, (sig,), False, active)]
    name, high, low = found.group(1), int(found[2]), int(found[3])
    bits = tuple(
        first(inputs, [f"{name}[{i}]", f"{name}{i}"])
        for i in range(min(high, low), max(high, low) + 1)
    )
    return [Port(name, role, bits[0].direction, bits, True, active)]


def _split(name: str) -> tuple[str, int | None, bool]:
    """Separa o radical e o índice de um nome de sinal.

    Parameters
    ----------
    name : str
        Nome do sinal (`DRAM_DQ[3]`, `DRAM_DQ3` ou `DRAM_CLK`).

    Returns
    -------
    tuple of (str, int or None, bool)
        Radical, índice e se o índice veio sem colchetes.
    """
    bracket = BRACKET.match(name)
    if bracket:
        return bracket.group(1), int(bracket.group(2)), False
    flat = _FLAT.match(name)
    if flat:
        return flat.group(1), int(flat.group(2)), True
    return name, None, False


def _direction(members: list[PinSignal], stem: str) -> str:
    """Resolve a direção de uma porta a partir dos seus bits.

    Parameters
    ----------
    members : list of PinSignal
        Os bits da porta.
    stem : str
        O radical, para a mensagem.

    Returns
    -------
    str
        `inout` se algum bit é bidirecional, senão a direção comum.

    Raises
    ------
    InputError
        Se os bits misturam entrada e saída.
    """
    kinds = {m.direction for m in members}
    if "inout" in kinds:
        return "inout"
    if len(kinds) > 1:
        raise InputError(f"signals of {stem} mix directions {sorted(kinds)}")
    return kinds.pop()


def group_ports(
    inputs: BoardInputs, role: str, prefixes: list[str]
) -> list[Port]:
    """Agrupa os sinais de uma memória em portas.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    role : str
        O tipo da memória.
    prefixes : list of str
        Prefixos do grupo (`DRAM`); um sinal pertence ao grupo se
        começa com o prefixo e `_`.

    Returns
    -------
    list of Port
        Uma porta por radical, na ordem em que aparece no `pins.yaml`.

    Raises
    ------
    InputError
        Se o grupo é vazio ou um barramento tem índice faltando.
    """
    parsed: dict[str, list[tuple[int | None, bool, PinSignal]]] = {}
    for sig in inputs.signals.values():
        if any(sig.name.startswith(f"{p}_") for p in prefixes):
            stem, index, flat = _split(sig.name)
            parsed.setdefault(stem, []).append((index, flat, sig))
    if not parsed:
        raise InputError(f"no signal of memory {role} ({prefixes}_*)")
    return [_stem_port(stem, items, role) for stem, items in parsed.items()]


def _stem_port(
    stem: str, items: list[tuple[int | None, bool, PinSignal]], role: str
) -> Port:
    """Monta a porta de um radical de sinal.

    Parameters
    ----------
    stem : str
        O radical.
    items : list of tuple
        Índice, se veio sem colchetes e o sinal de cada membro.
    role : str
        O papel.

    Returns
    -------
    Port
        Escalar quando há um membro sem colchetes ou nenhum índice;
        senão vetor.

    Raises
    ------
    InputError
        Se os índices não são contíguos a partir de 0.
    """
    indexed = [(i, sig) for i, _, sig in items if i is not None]
    if not indexed or (len(items) == 1 and items[0][1]):
        return scalar(items[0][2], role)
    ordered = sorted(indexed, key=lambda item: item[0])
    if [i for i, _ in ordered] != list(range(len(ordered))):
        raise InputError(f"signals of {stem} are not contiguous from 0")
    bits = tuple(sig for _, sig in ordered)
    return Port(stem, role, _direction(list(bits), stem), bits, True)


def scalar(sig: PinSignal, role: str) -> Port:
    """Monta uma porta escalar.

    Parameters
    ----------
    sig : PinSignal
        O sinal.
    role : str
        O papel da porta.

    Returns
    -------
    Port
        A porta, com o nome do sinal.
    """
    return Port(port_name(sig.name), role, sig.direction, (sig,), False)
