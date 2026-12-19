"""Lê a seção `connectors` de um arquivo de placa.

Nenhuma placa tem um conector `MIPI20` ou `MICTOR38`, então uma placa
adaptadora vai num cabeçalho de expansão. A seção diz que cabeçalhos da
placa recebem cada adaptadora. A plataforma escolhe os pinos do conector
em `debug_pins`.
"""

from typing import Any, cast

from riscv_tools.board_schema.fields import Section

CONNECTORS = ("MIPI20", "MICTOR38")


def parse_connectors(top: Section) -> dict[str, tuple[str, ...]]:
    """Lê a seção `connectors` de uma placa.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    dict of str to tuple of str
        Para cada conector, um grupo de sinais por cabeçalho que o
        recebe; vazio sem a seção.
    """
    section = top.section("connectors", required=False)
    found: dict[str, tuple[str, ...]] = {}
    if section is None:
        return found
    for name in section.names():
        if name not in CONNECTORS:
            section.fail(name, f"is not a connector ({', '.join(CONNECTORS)})")
            continue
        raw: Any = section.get(name)
        listed = cast("list[Any]", raw) if isinstance(raw, list) else [raw]
        if listed and all(isinstance(group, str) for group in listed):
            found[name] = tuple(cast("list[str]", listed))
        else:
            section.fail(name, "must be a group of signals or a list of them")
    return found
