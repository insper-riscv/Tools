"""The map of each memory of a platform, for `platform show`.

With free bases the app cannot add sizes to find where a memory sits, so
`show` lists each one with the base the Tools placed it at, and says
which memory holds each special role.
"""

from itertools import pairwise
from typing import Any, cast

from riscv_tools.memory_map import evaluate
from riscv_tools.memory_map.segments import SEGMENTS_KEY


def _entry(side: str, index: int, seg: dict[str, Any]) -> dict[str, Any]:
    """Describe one placed segment."""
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
    """List the gaps between the memories of a side, by address."""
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
    """Give the position in `memory.data` of each special role.

    The host words and the stack are in the memory of the highest
    address, the cache is declared by the first memory that is not
    `onchip` and `fetch` by the first memory.
    """
    top = max(range(len(data)), key=lambda i: evaluate(data[i]["base"]))
    cached = next((i for i, s in enumerate(data) if s["type"] != "onchip"), 0)
    return {
        "host_words_and_stack": top,
        "cache": cached,
        "fetch": 0 if data[0].get("fetch") else None,
    }


def memory_map(loaded: dict[str, Any]) -> dict[str, Any]:
    """Describe the memories of a loaded platform.

    Parameters
    ----------
    loaded : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    dict of {str: Any}
        `memories`, one entry per segment of `instructions` and `data`
        with the placed `base`, the `end` and the size; `holes`, the
        gaps between the memories of each side (they read zero and drop
        the writes); and `data_roles`, the position in `memory.data` of
        the memory that holds `host_words_and_stack`, the `cache` and
        the `fetch` (null when off). Empty without the segments.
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
