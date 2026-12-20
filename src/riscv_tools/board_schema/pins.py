"""Lê um arquivo de pinos e expande os grupos que a placa nomeia."""

import re
from typing import Any, cast

from riscv_tools.board_schema.fields import Section, raise_if
from riscv_tools.board_schema.model import IoRole, Pin

DIRECTIONS = ("in", "out", "inout")
CONFIRMATIONS = ("manual", "repo", "inferred")
_BUS = re.compile(r"^(\w+)\[(\d+):(\d+)\]$")
_BUS_2D = re.compile(r"^(\w+)\[(\d+):(\d+)\]\[(\d+):(\d+)\]$")


def _span(high: str, low: str) -> range:
    """Dá os índices de uma faixa escrita `[high:low]`.

    Parameters
    ----------
    high : str
        O primeiro índice.
    low : str
        O último índice.

    Returns
    -------
    range
        Os índices em ordem crescente.
    """
    first, last = sorted((int(high), int(low)))
    return range(first, last + 1)


def expand_group(spec: str) -> list[str]:
    """Lista os sinais de um grupo escrito como a placa o nomeia.

    Um grupo é um sinal (`CLOCK_50`, `KEY[0]`), vários sinais separados
    por vírgulas, um barramento (`LEDR[9:0]`, que vai de `LEDR[0]` a
    `LEDR[9]`) ou um barramento de barramentos (`HEX[5:0][6:0]`, que vai
    de `HEX0[0]` a `HEX5[6]`, um barramento por dígito).

    Parameters
    ----------
    spec : str
        O grupo.

    Returns
    -------
    list of str
        Os sinais, em ordem crescente. Os de uma lista mantêm a ordem
        escrita.
    """
    if "," in spec:
        return [n for part in spec.split(",") for n in expand_group(part)]
    flat = _BUS_2D.match(spec)
    if flat is not None:
        base, hi_a, lo_a, hi_b, lo_b = flat.groups()
        return [
            f"{base}{i}[{j}]"
            for i in _span(hi_a, lo_a)
            for j in _span(hi_b, lo_b)
        ]
    bus = _BUS.match(spec)
    if bus is not None:
        base, high, low = bus.groups()
        return [f"{base}[{i}]" for i in _span(high, low)]
    return [spec]


def group_count(spec: str) -> int:
    """Conta as unidades de um grupo, bits de barramento ou dígitos.

    Parameters
    ----------
    spec : str
        O grupo, como `expand_group` o lê.

    Returns
    -------
    int
        A largura do primeiro índice; 1 para um sinal só.
    """
    flat = _BUS_2D.match(spec)
    if flat is not None:
        return len(_span(flat.group(2), flat.group(3)))
    bus = _BUS.match(spec)
    if bus is not None:
        return len(_span(bus.group(2), bus.group(3)))
    return 1


def conflict_pins(raw: Any) -> set[str]:
    """Lista os pinos que o arquivo declara partilhados entre sinais.

    Parameters
    ----------
    raw : Any
        O arquivo de pinos lido.

    Returns
    -------
    set of str
        Os pinos de `conflicts`; vazio quando não há.
    """
    if not isinstance(raw, dict):
        return set()
    listed = cast("dict[str, Any]", raw).get("conflicts")
    if not isinstance(listed, list):
        return set()
    return {
        str(cast("dict[str, Any]", item).get("pin"))
        for item in cast("list[Any]", listed)
        if isinstance(item, dict)
    }


def parse_pins(raw: Any, label: str = "pins") -> list[Pin]:
    """Lê um arquivo de pinos, conferindo cada sinal.

    Parameters
    ----------
    raw : Any
        O YAML lido.
    label : str, optional
        O nome usado nas mensagens.

    Returns
    -------
    list of Pin
        Os sinais, na ordem do arquivo.

    Raises
    ------
    SchemaError
        Se um campo faltar, estiver escrito errado ou tiver o tipo
        errado.
    """
    problems: list[str] = []
    top = Section(label, raw, problems)
    top.text("board")
    top.text("device")
    top.get("notes")
    top.get("conflicts")
    found: list[Pin] = []
    listed = top.items("signals")
    for index, item in enumerate(listed):
        entry = Section(f"{label}.signals[{index}]", item, problems)
        name = entry.text("name")
        pin = entry.text("pin")
        standard = entry.text("io_standard")
        direction = entry.text("direction", choices=DIRECTIONS)
        entry.text("source", required=False)
        confirmed = entry.text("confirmed", choices=CONFIRMATIONS)
        entry.text("note", required=False)
        entry.done()
        if name and pin and standard and direction and confirmed:
            found.append(Pin(name, pin, standard, direction, confirmed))
    if not listed:
        problems.append(f"{label}.signals must name at least one signal")
    top.done()
    raise_if(problems)
    return found


def role_count(role: IoRole) -> int:
    """Conta as unidades de um papel de E/S, em todos os grupos.

    Parameters
    ----------
    role : IoRole
        O papel da placa.

    Returns
    -------
    int
        A soma do `group_count` de cada grupo, ou seja, os pinos do
        papel ou, no display, os seus dígitos.
    """
    return sum(group_count(spec) for spec in role.all_groups)


def role_signals(role: IoRole) -> list[str]:
    """Lista os sinais de um papel de E/S, grupo após grupo.

    Parameters
    ----------
    role : IoRole
        O papel da placa.

    Returns
    -------
    list of str
        Os sinais de cada grupo, como `expand_group` os lista.
    """
    return [name for spec in role.all_groups for name in expand_group(spec)]


def bracketed(name: str) -> str:
    """Escreve um nome de pino plano como um barramento nomeia os bits.

    Parameters
    ----------
    name : str
        O nome no arquivo de pinos.

    Returns
    -------
    str
        `HSMC_CLKIN_N1` como `HSMC_CLKIN_N[1]`; o próprio nome quando
        não termina em dígitos.
    """
    found = re.fullmatch(r"(.*[A-Za-z_])(\d+)", name)
    return name if found is None else f"{found[1]}[{found[2]}]"
