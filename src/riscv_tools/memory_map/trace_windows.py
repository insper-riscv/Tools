"""As janelas dos componentes de trace em `peripherals`.

O SoC do Platform instancia o codificador, o funil e o destino de
`DBG_TRACE_SINK` quando a plataforma liga `DBG_TRACE`, e cada um tem os
registradores numa janela própria, listada por nome em `peripherals`:

| Janela | Quando existe |
| --- | --- |
| `TRACE_ENCODER` | Sempre |
| `TRACE_RAM` | `DBG_TRACE_SINK` `RAM` |
| `TRACE_PIB` | `DBG_TRACE_SINK` `PIB` |
| `TRACE_ATB` | `DBG_TRACE_SINK` `ATB` |
| `TRACE_FUNNEL` | Opcional |

Com `DBG_TRACE`, a janela de um destino que não é o escolhido fica sem
componente e é aceita, para que uma variante de `--set` troque o destino
sem mudar o mapa. O `soc` confere as janelas obrigatórias na elaboração.
"""

from typing import Any, cast

from riscv_tools.memory_map.core import Mismatch
from riscv_tools.memory_map.core_profile import CORE_PARAMETERS
from riscv_tools.memory_map.expressions import evaluate

ENCODER = "TRACE_ENCODER"
FUNNEL = "TRACE_FUNNEL"
SINKS = {"RAM": "TRACE_RAM", "PIB": "TRACE_PIB", "ATB": "TRACE_ATB"}
NAMES = (ENCODER, FUNNEL, *SINKS.values())
# Cada componente da Trace Control Interface decodifica 4 KiB.
WINDOW_BYTES = 4096


def _wanted(chosen: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Dá as janelas obrigatórias e as permitidas da plataforma."""
    if str(chosen.get("DBG_TRACE", "false")).lower() != "true":
        return set[str](), set[str]()
    sink = SINKS.get(str(chosen.get("DBG_TRACE_SINK", "RAM")))
    needed: set[str] = {ENCODER}
    if sink:
        needed.add(sink)
    return needed, set(NAMES)


def _size_problem(name: str, item: dict[str, Any]) -> list[str]:
    """Recusa uma janela menor que o bloco de registradores."""
    if "size" not in item:
        return []
    size = evaluate(item["size"])
    if size >= WINDOW_BYTES:
        return []
    return [f"peripheral {name} needs {WINDOW_BYTES} bytes, not {size}"]


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere as janelas de trace de uma plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of Mismatch
        V-D1 (janela que falta), V-D2 (janela sem o componente) e V-D3
        (janela menor que 4 KiB); vazio sem problemas.
    """
    written: Any = platform.get("peripherals")
    listed = cast("list[Any]", written) if isinstance(written, list) else []
    found = {
        str(item.get("name")): item
        for item in cast("list[dict[str, Any]]", listed)
        if str(item.get("name")) in NAMES and "kind" not in item
    }
    chosen = cast("dict[str, Any]", platform.get(CORE_PARAMETERS) or {})
    needed, allowed = _wanted(chosen)
    texts = [
        f"V-D1 DBG_TRACE needs the peripheral {name}"
        for name in sorted(needed - set(found))
    ]
    texts += [
        f"V-D2 peripheral {name} has no component with these "
        "DBG_TRACE* parameters"
        for name in sorted(set(found) - allowed)
    ]
    texts += [
        f"V-D3 {text}"
        for name, item in found.items()
        for text in _size_problem(name, item)
    ]
    return [Mismatch("platform", "", text) for text in texts]
