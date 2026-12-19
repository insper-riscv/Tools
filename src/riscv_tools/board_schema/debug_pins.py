"""Lê a seção `debug_pins` de um `platform.yaml`.

Ela diz que sinal da placa leva cada sinal de depuração e de trace, com
os nomes do arquivo de pinos:

    debug_pins:
      jtag: {tck: ".", tms: ".", tdi: ".", tdo: ".", trst_n: "."}
      trace: {clk: "...", data: "...", aux: "..."}

`data` vai do bit 0 em diante. `aux` são os pinos 18 e 20 do `MIPI20`,
deixados para gatilhos ou uma UART.
"""

from typing import Any, cast

from riscv_tools.board_schema.pins import expand_group

SECTION = "debug_pins"
# As chaves de cada grupo e quantos sinais cada uma aceita.
KEYS = {
    "jtag": {"tck": 1, "tms": 1, "tdi": 1, "tdo": 1, "trst_n": 1},
    "trace": {"clk": 1, "data": 16, "aux": 2},
}


def _names(value: Any) -> tuple[str, ...]:
    """Lista os sinais de um grupo ou de uma lista de grupos."""
    listed = cast("list[Any]", value) if isinstance(value, list) else [value]
    if not all(isinstance(spec, str) and spec for spec in listed):
        return ()
    return tuple(
        name
        for spec in cast("list[str]", listed)
        for name in expand_group(spec)
    )


def _group(
    group: str, written: Any
) -> tuple[dict[str, tuple[str, ...]], list[str]]:
    """Lê `debug_pins.jtag` ou `debug_pins.trace`."""
    where = f"{SECTION}.{group}"
    if not isinstance(written, dict):
        return {}, [f"{where} must be a mapping"]
    found: dict[str, tuple[str, ...]] = {}
    problems: list[str] = []
    allowed = KEYS[group]
    for key, value in cast("dict[str, Any]", written).items():
        names = _names(value)
        if key not in allowed:
            listed = ", ".join(allowed)
            problems.append(f"{where}.{key} is not one of {listed}")
        elif not 1 <= len(names) <= allowed[key]:
            problems.append(
                f"{where}.{key} must name from 1 to {allowed[key]} signal(s)"
            )
        else:
            found[f"{group}.{key}"] = names
    return found, problems


def parse_debug_pins(
    platform: dict[str, Any],
) -> tuple[dict[str, tuple[str, ...]], list[str]]:
    """Lê o `debug_pins` de uma plataforma, sinal por sinal.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    tuple of (dict of str to tuple of str, list of str)
        Os sinais da placa de cada chave (`jtag.tck`, `trace.data`) e os
        problemas da seção; ambos vazios sem ela.
    """
    if SECTION not in platform:
        return {}, []
    written: Any = platform[SECTION]
    if not isinstance(written, dict):
        return {}, [f"{SECTION} must be a mapping"]
    found: dict[str, tuple[str, ...]] = {}
    problems: list[str] = []
    for group, value in cast("dict[str, Any]", written).items():
        if group not in KEYS:
            problems.append(f"{SECTION}.{group} is not one of jtag, trace")
            continue
        read, bad = _group(group, value)
        found |= read
        problems += bad
    return found, problems
