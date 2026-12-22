"""As portas de barramento, depuração e vídeo da placa."""

from dataclasses import replace

from riscv_tools.board_inputs import BoardInputs, InputError
from riscv_tools.board_ports.debug import ROLE as DEBUG_ROLE
from riscv_tools.board_ports.debug import debug_signals, spelled_in
from riscv_tools.board_ports.model import (
    Port,
    PortLink,
    PortPlan,
    group_ports,
    pin_signal,
    port_name,
    vector_port,
)
from riscv_tools.board_ports.overrides import (
    missing_problems,
    signal_problems,
)
from riscv_tools.board_ports.placement import Placement, placements


def _video_ports(inputs: BoardInputs, place: Placement) -> list[Port]:
    """Monta as portas da saída de vídeo, uma por sinal do prefixo.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    place : Placement
        O periférico `video` e o prefixo dos sinais.

    Returns
    -------
    list of Port
        As portas `VGA_R`, `VGA_G` e assim por diante, todas de saída.
    """
    prefix = str((place.pins or {})["video"])
    made = group_ports(inputs, "video", [prefix])
    return [
        replace(
            port,
            direction="out",
            link=PortLink(
                owner=place.name, pin=port.name[len(prefix) + 1 :].lower()
            ),
        )
        for port in made
    ]


def _chosen_port(inputs: BoardInputs, place: Placement, pin: str) -> Port:
    """Monta a porta de um pino cujos sinais o `pins` escolheu.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    place : Placement
        O periférico.
    pin : str
        O pino do papel.

    Returns
    -------
    Port
        Com um sinal, a porta leva o nome dele. Com vários, que podem
        vir de barramentos diferentes, leva o do periférico e do pino.
    """
    signals = tuple(pin_signal(inputs, n) for n in place.custom[pin])
    if len(signals) == 1:
        name = port_name(signals[0].name)
    else:
        name = f"{place.name}_{pin}_pins"
    return Port(name, place.kind.role, "", signals, len(signals) > 1)


def _placement_ports(inputs: BoardInputs, place: Placement) -> list[Port]:
    """Monta as portas de um periférico externo.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    place : Placement
        O periférico e os sinais da cópia do papel.

    Returns
    -------
    list of Port
        Uma porta por pino do papel que a cópia liga, com a direção do
        registro de `kinds` e o dono.
    """
    if place.kind.role == "video":
        return _video_ports(inputs, place)
    ports: list[Port] = []
    wired = place.pins or {}
    for pin in place.variant.pins if place.variant else ():
        if pin.name not in wired:
            continue
        made = (
            [_chosen_port(inputs, place, pin.name)]
            if pin.name in place.custom
            else vector_port(inputs, place.kind.role, wired[pin.name], "high")
        )
        ports += [
            replace(
                port,
                direction=pin.direction,
                link=PortLink(owner=place.name, pin=pin.name),
            )
            for port in made
        ]
    return ports


def bus_ports(inputs: BoardInputs) -> PortPlan:
    """Monta as portas dos periféricos externos da plataforma.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.

    Returns
    -------
    PortPlan
        As portas e os avisos dos periféricos opcionais que a placa
        não atende.

    Raises
    ------
    InputError
        Se a placa não atende um periférico obrigatório.
    """
    ports: list[Port] = []
    warnings: list[str] = []
    name = inputs.board.get("board")
    for place in placements(inputs.platform, inputs.board):
        refused = missing_problems(place) + signal_problems(
            place, inputs.signals
        )
        if refused:
            raise InputError(f"E {refused[0]}")
        if place.pins is not None:
            ports += _placement_ports(inputs, place)
        elif place.need == "required":
            raise InputError(
                f"E peripheral {place.name} required but board {name!r}: "
                f"{place.reason}"
            )
        else:
            warnings.append(
                f"W peripheral {place.name} optional and not on board "
                f"{name!r} ({place.reason}); it is omitted"
            )
    return PortPlan(tuple(ports), warnings)


def _split_shared(port: Port, taken: set[str]) -> list[Port]:
    """Divide uma porta de expansão que tem pinos de um periférico.

    Parameters
    ----------
    port : Port
        Uma porta do papel `gpio`.
    taken : set of str
        Os pinos do dispositivo que os periféricos externos usam.

    Returns
    -------
    list of Port
        A própria porta, quando nenhum pino dela está em uso; senão uma
        porta de um bit por pino, e as dos pinos em uso ficam com o
        apelido `open`, sem porta no topo nem atribuição de pino.
    """
    if not any(sig.pin in taken for sig in port.signals):
        return [port]
    return [
        replace(
            port,
            name=port_name(sig.name),
            direction=port.direction,
            signals=(sig,),
            vector=False,
            link=replace(port.link, alias="open" if sig.pin in taken else ""),
        )
        for sig in port.signals
    ]


def yield_to_buses(ports: list[Port], buses: tuple[Port, ...]) -> list[Port]:
    """Tira das portas de expansão os pinos dos periféricos externos.

    Parameters
    ----------
    ports : list of Port
        As portas dos papéis de E/S.
    buses : tuple of Port
        As portas dos periféricos externos.

    Returns
    -------
    list of Port
        As mesmas portas, com as de `gpio` divididas onde um periférico
        usa um pino delas.
    """
    taken = {sig.pin for port in buses for sig in port.signals}
    return [
        part
        for port in ports
        for part in (
            _split_shared(port, taken) if port.role == "gpio" else [port]
        )
    ]


def debug_ports(inputs: BoardInputs) -> list[Port]:
    """Monta as portas de `debug_pins`.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.

    Returns
    -------
    list of Port
        Uma porta por chave, com o `pin` igual à chave.
    """
    return [
        Port(
            port.name,
            DEBUG_ROLE,
            port.direction,
            tuple(
                pin_signal(inputs, spelled_in(inputs.signals, name))
                for name in names
            ),
            port.vector,
            link=PortLink(pin=key),
        )
        for key, port, names in debug_signals(inputs.platform)
    ]
