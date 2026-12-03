"""Os segmentos de um lado da memória e o envelope deles.

`memory.instructions` e `memory.data` são listas de segmentos, um por
memória. O resto do `riscv-tools` enxerga cada lado como uma só faixa de
endereços, o envelope, de onde saem as regiões `FLASH` e `RAM`. A
plataforma lida guarda as duas listas em `SEGMENTS_KEY`, com os nomes
`instructions` e `data`.
"""

from itertools import pairwise
from typing import Any, cast

from riscv_tools.memory_map.expressions import evaluate

# Chave interna da plataforma lida com os segmentos de cada lado.
SEGMENTS_KEY = "_segments"
TYPES = ("flash", "sdram", "sram", "onchip", "emulated")
_SEGMENT_KEYS = (
    "type",
    "base",
    "size",
    "on_bus",
    "cache",
    "latency",
    "sector_bytes",
    "offset",
    "fetch",
)
# O topo gerado e o SoC ainda atendem uma só memória por lado.
_MAX_SEGMENTS = 1


def mapping(value: Any, what: str) -> dict[str, Any]:
    """Confere que um valor é um mapeamento.

    Parameters
    ----------
    value : Any
        O valor.
    what : str
        O que ele é, para a mensagem.

    Returns
    -------
    dict of {str: Any}
        O valor.

    Raises
    ------
    ValueError
        Se não for um mapeamento.
    """
    if not isinstance(value, dict):
        raise ValueError(f"{what} must be a mapping")
    return cast("dict[str, Any]", value)


def _check_keys(seg: dict[str, Any], where: str) -> None:
    """Confere as chaves de um segmento.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    where : str
        `memory.instructions` ou `memory.data`, para a mensagem.

    Raises
    ------
    ValueError
        Se o segmento tiver uma chave antiga (`kind`, `exec`,
        `external`, `backend`, `device`) ou desconhecida, ou não tiver
        `type`, `base` ou `size`.
    """
    for old in ("kind", "exec", "external", "backend", "device"):
        if old in seg:
            raise ValueError(
                f"{where}.{old} no longer exists: use `type` and `on_bus`"
            )
    extra = sorted(str(key) for key in seg if key not in _SEGMENT_KEYS)
    if extra:
        raise ValueError(f"{where} has unknown keys {extra}")
    missing = [key for key in ("type", "base", "size") if key not in seg]
    if missing:
        raise ValueError(f"{where}.{missing[0]} is required")


def _segment(raw: Any, side: str, index: int) -> dict[str, Any]:
    """Lê um segmento da lista de um lado.

    Parameters
    ----------
    raw : Any
        O item da lista.
    side : str
        `instructions` ou `data`.
    index : int
        A posição na lista.

    Returns
    -------
    dict of {str: Any}
        O segmento.

    Raises
    ------
    ValueError
        Se as chaves não valerem, o tipo não existir ou o lado não o
        aceitar.
    """
    where = f"memory.{side}"
    seg = mapping(raw, f"{where}[{index}]")
    _check_keys(seg, where)
    if side == "instructions" and "fetch" in seg:
        raise ValueError(f"{where}.fetch only belongs to the data segment")
    if seg["type"] not in TYPES:
        raise ValueError(
            f"{where}.type {seg['type']!r} must be one of {list(TYPES)}"
        )
    if side == "data" and seg["type"] == "flash":
        raise ValueError(
            "memory.data.type flash is not allowed: flash is not data "
            "memory, the CPU does not write it by ordinary access"
        )
    return seg


def read_segments(raw: Any, side: str) -> list[dict[str, Any]]:
    """Lê a lista de segmentos de um lado.

    Parameters
    ----------
    raw : Any
        O valor de `memory.instructions` ou de `memory.data`.
    side : str
        `instructions` ou `data`.

    Returns
    -------
    list of dict of {str: Any}
        Os segmentos, na ordem do arquivo.

    Raises
    ------
    ValueError
        Se o valor não for uma lista, estiver vazia, tiver mais de um
        segmento ou um deles não valer.
    """
    where = f"memory.{side}"
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a list of segments")
    items = cast("list[Any]", raw)
    if len(items) > _MAX_SEGMENTS:
        raise ValueError(f"{where}: vários segmentos ainda não são suportados")
    if not items:
        raise ValueError(f"{where} needs one segment")
    return [_segment(item, side, index) for index, item in enumerate(items)]


def envelope(listed: list[dict[str, Any]], side: str) -> dict[str, Any]:
    """Dá a faixa de endereços que os segmentos de um lado ocupam.

    Com um só segmento, o envelope repete o `base`, o `size` e o
    `offset` como foram escritos. Com vários, eles têm de estar em
    endereços seguidos, na ordem da lista; o `base` é o do primeiro, o
    `size` é a soma e não há `offset`, que pertence a cada chip.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos, pelo menos um.
    side : str
        `instructions` ou `data`, para a mensagem.

    Returns
    -------
    dict of {str: Any}
        `base`, `size` e, com um só segmento que o tenha, `offset`.

    Raises
    ------
    ValueError
        Se um segmento não começar onde o anterior termina.
    """
    first = listed[0]
    if len(listed) == 1:
        keys = ("base", "size", "offset")
        return {key: first[key] for key in keys if key in first}
    spans = [(evaluate(s["base"]), evaluate(s["size"])) for s in listed]
    for index, (before, after) in enumerate(pairwise(spans), start=1):
        end = before[0] + before[1]
        if after[0] != end:
            raise ValueError(
                f"memory.{side}[{index}].base must be {end:#x}, where the "
                "segment before it ends"
            )
    return {"base": first["base"], "size": sum(size for _, size in spans)}
