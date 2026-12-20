"""O mapa de cada memória de uma plataforma, para o `platform show`.

Com bases livres, o app não pode somar tamanhos para achar onde uma
memória fica. Por isso o `show` lista cada uma com a base em que o Tools
a colocou e diz qual memória exerce cada papel especial.
"""

from itertools import pairwise
from typing import Any, cast

from riscv_tools.memory_map import evaluate
from riscv_tools.memory_map.segments import SEGMENTS_KEY


def _entry(side: str, index: int, seg: dict[str, Any]) -> dict[str, Any]:
    """Descreve um segmento já posicionado."""
    base = evaluate(seg["base"])
    size = evaluate(seg["size"])
    return {
        "side": side,
        "index": index,
        "type": seg["type"],
        "base": f"0x{base:08X}",
        "end": f"0x{base + size:08X}",
        "size_bytes": size,
        "on_bus": bool(seg.get("on_bus", seg["type"] != "onchip")),
    }


def _holes(listed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lista os vãos entre as memórias de um lado, por endereço."""
    spans = sorted(
        (evaluate(s["base"]), evaluate(s["base"]) + evaluate(s["size"]))
        for s in listed
    )
    return [
        {"base": f"0x{end:08X}", "size_bytes": start - end}
        for (_, end), (start, _) in pairwise(spans)
        if start > end
    ]


def _roles(data: list[dict[str, Any]]) -> dict[str, Any]:
    """Dá a posição em `memory.data` de cada papel especial.

    As palavras do host e a pilha ficam na memória de endereço mais
    alto. A cache é declarada pela primeira memória que não é `onchip`,
    e o `fetch` pela primeira memória.
    """
    top = max(range(len(data)), key=lambda i: evaluate(data[i]["base"]))
    cached = next((i for i, s in enumerate(data) if s["type"] != "onchip"), 0)
    return {
        "host_words_and_stack": top,
        "cache": cached,
        "fetch": 0 if data[0].get("fetch") else None,
    }


def memory_map(loaded: dict[str, Any]) -> dict[str, Any]:
    """Descreve as memórias de uma plataforma carregada.

    Parameters
    ----------
    loaded : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: Any}
        `memories`, uma entrada por segmento de `instructions` e `data`
        com a `base` atribuída, o `end` e o tamanho; `holes`, os vãos
        entre as memórias de cada lado (leem zero e descartam as
        escritas); e `data_roles`, a posição em `memory.data` da memória
        que exerce `host_words_and_stack`, a `cache` e o `fetch` (null
        quando desligado). Vazio sem os segmentos.
    """
    sides = cast("dict[str, list[dict[str, Any]]]", loaded.get(SEGMENTS_KEY))
    if not sides:
        return {}
    return {
        "memories": [
            _entry(side, index, seg)
            for side in ("instructions", "data")
            for index, seg in enumerate(sides[side])
        ],
        "holes": {side: _holes(sides[side]) for side in sides},
        "data_roles": _roles(sides["data"]),
    }
