"""Transforma papéis de E/S, relógio, reset e memórias em portas.

Os geradores de pinos, de `.sdc` e de topo leem as mesmas portas, de
modo que o nome, a largura e o pino de cada sinal nascem aqui uma só
vez. Os nomes de pino do `pins.yaml` aceitam dois formatos de
barramento, `LEDR[3]` e `LEDR3`; a porta é sempre um vetor `LEDR`.
"""

import re
from dataclasses import replace
from typing import Any, cast

from riscv_tools.board_inputs import BoardInputs, InputError
from riscv_tools.board_ports.blocks import missing_block_roles
from riscv_tools.board_ports.buses import (
    bus_ports,
    debug_ports,
    yield_to_buses,
)
from riscv_tools.board_ports.model import (
    BRACKET,
    Port,
    PortLink,
    PortPlan,
    first,
    group_ports,
    pin_signal,
    scalar,
    vector_port,
)
from riscv_tools.board_schema.board import IO_ROLES
from riscv_tools.memory_map.board_gpio import board_gpio_list
from riscv_tools.memory_map.parts import part_devices

_SEGMENTS = 7
# Papéis de E/S, na ordem em que viram portas.
# O vídeo não vira porta aqui, porque os pinos dele entram junto com o
# periférico.
PORT_ROLES = tuple(role for role in IO_ROLES if role != "video")
_MEMORY_KEYS = ("sdram", "sram", "nor")
_DISPLAY = re.compile(r"^(\w+)\[(\d+):(\d+)\]\[(\d+):(\d+)\]$")


def _display_ports(inputs: BoardInputs, spec: str, active: str) -> list[Port]:
    """Monta uma porta por dígito de um display `HEX[5:0][6:0]`.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    spec : str
        O grupo do `board.yaml`.
    active : str
        Polaridade do papel.

    Returns
    -------
    list of Port
        Uma porta `HEX<d>` por dígito, em ordem crescente.

    Raises
    ------
    InputError
        Se a grafia do grupo não é a do display.
    """
    found = _DISPLAY.match(spec)
    if found is None:
        raise InputError(
            f"io.display signals {spec!r}: expected NAME[d:d][s:s]"
        )
    name = found.group(1)
    digits = sorted((int(found[2]), int(found[3])))
    segments = sorted((int(found[4]), int(found[5])))
    ports: list[Port] = []
    for digit in range(digits[0], digits[1] + 1):
        bits = tuple(
            first(
                inputs,
                [f"{name}{digit}[{seg}]", f"{name}{digit}{seg}"],
            )
            for seg in range(segments[0], segments[1] + 1)
        )
        ports.append(
            Port(f"{name}{digit}", "display", "out", bits, True, active)
        )
    return ports


def _both_ways(port: Port) -> Port:
    """Faz `inout` a porta de um papel bidirecional.

    A porta de um pino só de entrada do dispositivo continua `in`.
    """
    if port.direction == "in":
        return port
    return replace(port, direction="inout")


def _role_ports(
    inputs: BoardInputs, role: str, found: dict[str, Any]
) -> list[Port]:
    """Monta as portas de um papel de E/S.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    role : str
        O papel.
    found : dict of {str: Any}
        O papel no `board.yaml`: `signals`, `active`, os `groups` (um
        vetor por grupo, na ordem em que os pinos do papel são
        numerados) e `bidirectional`.

    Returns
    -------
    list of Port
        As portas do papel; `inout` quando o papel é bidirecional,
        salvo os pinos que o `pins.yaml` diz serem só de entrada.
    """
    active = str(found.get("active", "high"))
    groups = [str(g) for g in found.get("groups") or [found["signals"]]]
    if role == "display":
        return _display_ports(inputs, groups[0], active)
    ports = [
        port
        for spec in groups
        for port in vector_port(inputs, role, spec, active)
    ]
    if found.get("bidirectional"):
        ports = [_both_ways(port) for port in ports]
    return ports


def _offered_ports(inputs: BoardInputs, role: str) -> tuple[list[Port], int]:
    """Monta as portas que a placa oferece para um papel.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    role : str
        O papel.

    Returns
    -------
    tuple of (list of Port, int)
        As portas e quantos itens elas dão (dígitos, no display).
    """
    offered = cast(dict[str, Any], inputs.board.get("io") or {})
    found = cast(dict[str, Any], offered.get(role) or {})
    if not found:
        return [], 0
    made = _role_ports(inputs, role, found)
    items = sum(p.width for p in made)
    return made, items // _SEGMENTS if role == "display" else items


def _io_ports(inputs: BoardInputs) -> PortPlan:
    """Monta as portas dos papéis de E/S que a plataforma pede.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.

    Returns
    -------
    PortPlan
        As portas e os avisos de papel opcional ausente.

    Raises
    ------
    InputError
        Se um papel obrigatório falta ou tem menos bits que o pedido.
    """
    wanted = cast(dict[str, Any], inputs.platform.get("io") or {})
    name = inputs.board.get("board")
    ports: list[Port] = []
    warnings: list[str] = []
    for role in PORT_ROLES:
        request = cast(dict[str, Any], wanted.get(role) or {})
        if not request:
            continue
        count = int(request.get("count", 0))
        made, have = _offered_ports(inputs, role)
        if have >= count:
            ports.extend(made)
        elif request.get("need") == "required":
            raise InputError(
                f"E io.{role} count {count} required but board {name!r} "
                f"has {have or 'none'}"
            )
        else:
            warnings.append(
                f"W io.{role} optional and not on board {name!r}; the "
                f"{role} peripheral is omitted"
            )
    return PortPlan(tuple(ports), warnings)


def _with_block_ports(inputs: BoardInputs, io: PortPlan) -> PortPlan:
    """Junta às portas do `io` as dos papéis que os blocos usam."""
    ports = list(io.ports)
    present = {port.role for port in ports}
    for role, block in missing_block_roles(inputs.platform, present).items():
        made, count = _offered_ports(inputs, role)
        if not count:
            board = inputs.board.get("board")
            raise InputError(
                f"peripheral {block}: board {board!r} has no {role} role"
            )
        ports.extend(made)
    return PortPlan(tuple(ports), io.warnings)


def _used_devices(inputs: BoardInputs) -> list[str]:
    """Lista os dispositivos que os backends da plataforma usam.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.

    Returns
    -------
    list of str
        Os valores de `device` dos backends `dispositivo`.
    """
    memory = cast(dict[str, Any], inputs.platform.get("memory") or {})
    regions = [
        cast(dict[str, Any], r) for r in memory.values() if isinstance(r, dict)
    ]
    return [
        str(r["device"])
        for r in regions
        if r.get("backend") == "dispositivo"
        and r.get("device") in _MEMORY_KEYS
    ] + part_devices(inputs.platform)


def _memory_ports(inputs: BoardInputs) -> list[Port]:
    """Monta as portas das memórias de dispositivo que a plataforma usa.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.

    Returns
    -------
    list of Port
        As portas das memórias, uma memória após a outra.

    Raises
    ------
    InputError
        Se a plataforma pede um dispositivo que a placa não tem.
    """
    offered = cast(dict[str, Any], inputs.board.get("memories") or {})
    used = _used_devices(inputs)
    ports: list[Port] = []
    for kind in (k for k in _MEMORY_KEYS if k in used):
        if kind not in offered:
            raise InputError(
                f"E memory device {kind} is not provided by board "
                f"{inputs.board.get('board')!r}; use backend emulado"
            )
        ports.extend(
            group_ports(inputs, kind, _prefixes(offered[kind]["signals"]))
        )
    return ports


def _prefixes(raw: object) -> list[str]:
    """Lê os prefixos de um grupo de sinais de memória.

    Parameters
    ----------
    raw : object
        O campo `signals` da memória: um texto ou uma lista de textos.

    Returns
    -------
    list of str
        Os prefixos.
    """
    if isinstance(raw, list):
        return [str(p) for p in cast(list[Any], raw)]
    return [str(raw)]


def _uart_ports(inputs: BoardInputs) -> list[Port]:
    """Monta as portas da UART de pinos quando o console as pede.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.

    Returns
    -------
    list of Port
        As portas `rx` e `tx`; vazio com o console `jtag`.

    Raises
    ------
    InputError
        Se o console é `pins` e a placa não declara a UART.
    """
    if inputs.platform.get("console") != "pins":
        return []
    console = cast(dict[str, Any], inputs.board.get("console") or {})
    uart = cast(dict[str, Any], console.get("uart") or {})
    if not uart:
        raise InputError(
            f"E console pins needs console.uart but board "
            f"{inputs.board.get('board')!r} declares none; use console jtag"
        )
    return [
        scalar(pin_signal(inputs, str(uart["rx"])), "uart"),
        scalar(pin_signal(inputs, str(uart["tx"])), "uart"),
    ]


def _reset_port(
    inputs: BoardInputs, reset: dict[str, Any], io: list[Port]
) -> Port:
    """Monta a porta de reset, ou o apelido de um bit de outra porta.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.
    reset : dict of {str: Any}
        O `clocks.reset` da placa.
    io : list of Port
        As portas de E/S já montadas.

    Returns
    -------
    Port
        Uma porta com pino próprio, ou com `alias` quando o sinal de
        reset é um bit (`KEY[0]`) de uma porta de E/S.
    """
    name = str(reset["signal"])
    sig = pin_signal(inputs, name)
    active = str(reset["active"])
    bracket = BRACKET.match(name)
    if bracket is not None:
        for port in io:
            if port.vector and name in port.bit_names:
                alias = f"{port.name}({bracket.group(2)})"
                link = PortLink(alias=alias)
                return Port(name, "reset", "in", (sig,), False, active, link)
        name = f"{bracket.group(1)}_{bracket.group(2)}"
    return Port(name, "reset", "in", (sig,), False, active)


def build_ports(inputs: BoardInputs) -> PortPlan:
    """Monta todas as portas do topo de uma plataforma numa placa.

    A ordem é relógio de referência, reset, papéis de E/S, console por
    pinos e memórias de dispositivo.

    Parameters
    ----------
    inputs : BoardInputs
        Os dados da placa.

    Returns
    -------
    PortPlan
        As portas e os avisos.
    """
    clocks = cast(dict[str, Any], inputs.board.get("clocks") or {})
    reference = next(
        c
        for c in cast(list[dict[str, Any]], clocks["inputs"])
        if c["name"] == clocks["reference"]
    )
    reset = cast(dict[str, Any], clocks["reset"])
    io = _with_block_ports(inputs, _io_ports(inputs))
    if board_gpio_list(inputs.platform) and not any(
        p.role == "gpio" for p in io.ports
    ):
        expansion, count = _offered_ports(inputs, "gpio")
        if not count:
            raise InputError(
                "Expansion GPIO requested but board has no gpio role"
            )
        io = PortPlan(io.ports + tuple(expansion), io.warnings)
    head = [
        Port(
            str(reference["signal"]),
            "clock",
            "in",
            (pin_signal(inputs, str(reference["signal"])),),
            False,
        ),
        _reset_port(inputs, reset, list(io.ports)),
    ]
    buses = bus_ports(inputs)
    debug = tuple(debug_ports(inputs))
    return PortPlan(
        tuple(
            head
            + yield_to_buses(list(io.ports), buses.ports + debug)
            + _uart_ports(inputs)
        )
        + tuple(_memory_ports(inputs))
        + buses.ports
        + debug,
        io.warnings + buses.warnings,
    )


def memory_clock_port(ports: tuple[Port, ...], role: str) -> Port | None:
    """Acha a porta do relógio que sai pelo pino de uma memória.

    Parameters
    ----------
    ports : tuple of Port
        As portas do topo.
    role : str
        O tipo da memória.

    Returns
    -------
    Port or None
        A porta escalar de saída cujo nome termina em `CLK`.
    """
    for port in ports:
        if (
            port.role == role
            and not port.vector
            and port.name.upper().endswith("CLK")
        ):
            return port
    return None
