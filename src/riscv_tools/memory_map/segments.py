"""Os segmentos de um lado da memória e o envelope deles.

`memory.instructions` e `memory.data` são listas de segmentos, um por
memória. O resto do `riscv-tools` enxerga cada lado como uma só faixa de
endereços, o envelope, de onde saem as regiões `FLASH` e `RAM`. A
plataforma lida guarda as duas listas em `SEGMENTS_KEY`, com os nomes
`instructions` e `data`.

Os dois lados aceitam várias memórias, atrás de decodificadores de
faixas no topo da placa.

- Os tipos das instruções são `emulated`, `flash` (o chip NOR),
  `sdram` e `sram`; os dos dados são `emulated`, `sdram` e `sram`. Há
  no máximo um de cada chip por lado, porque cada chip existe uma vez
  na placa.
- Todas ficam no barramento (`on_bus: true`).
- Ficam em endereços seguidos; a `base` omitida é calculada e o `size`
  é múltiplo de 4 KiB. A primeira memória de instruções sem `base`
  começa onde a BOOT_MEMORY termina, e a primeira de dados a declara.
- Só o primeiro segmento declara `cache`, a única cache do lado, e
  `fetch`, que nos dados vale para todas as memórias.
- O boot e os bancos A e B ficam na primeira memória de instruções, e
  as palavras do hospedeiro e a pilha na última de dados.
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
# Os tipos que o decodificador de faixas junta em cada lado, e os que
# são um chip da placa.
_SEVERAL = {
    "instructions": ("emulated", "flash", "sdram", "sram"),
    "data": ("emulated", "sdram", "sram"),
}
_CHIPS = ("flash", "sdram", "sram")
_CACHE_NAME = {"instructions": "instruction", "data": "data"}
# Chaves que só um tipo de segmento entende.
_ONLY_OF = {
    "latency": ("emulated",),
    "sector_bytes": ("emulated",),
    "offset": ("sdram", "sram"),
}
PAGE = 4096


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


def _check_keys(seg: dict[str, Any], where: str, first: bool) -> None:
    """Confere as chaves de um segmento.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    where : str
        `memory.instructions` ou `memory.data`, para a mensagem.
    first : bool
        É o primeiro segmento da lista.

    Raises
    ------
    ValueError
        Se o segmento tiver uma chave antiga (`kind`, `exec`,
        `external`, `backend`, `device`) ou desconhecida, ou não tiver
        `type` ou `size`, ou, no primeiro dos dados, `base`.
    """
    for old in ("kind", "exec", "external", "backend", "device"):
        if old in seg:
            raise ValueError(
                f"{where}.{old} no longer exists: use `type` and `on_bus`"
            )
    extra = sorted(str(key) for key in seg if key not in _SEGMENT_KEYS)
    if extra:
        raise ValueError(f"{where} has unknown keys {extra}")
    needed = ("type", "size")
    if where == "memory.data" and first:
        needed = ("type", "base", "size")
    missing = [key for key in needed if key not in seg]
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
    _check_keys(seg, where, index == 0)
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


def _first_only_problem(
    seg: dict[str, Any], side: str, index: int
) -> str | None:
    """Diz que chave do lado um segmento depois do primeiro escreveu.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    side : str
        `instructions` ou `data`.
    index : int
        A posição na lista.

    Returns
    -------
    str or None
        O problema, ou None.
    """
    if index and "cache" in seg:
        return (
            f"has a cache: the side has one {_CACHE_NAME[side]} cache, "
            "declared in the first segment"
        )
    if index and "fetch" in seg:
        return "has fetch: declare it in the first segment, for the side"
    if side == "data" and "sector_bytes" in seg:
        return "has sector_bytes, which only an instruction memory has"
    return None


def _several_problem(seg: dict[str, Any], side: str, index: int) -> str | None:
    """Diz por que um segmento não pode estar numa lista de vários.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento, com as chaves já conferidas.
    side : str
        `instructions` ou `data`.
    index : int
        A posição na lista.

    Returns
    -------
    str or None
        O problema, ou None.
    """
    kind = seg["type"]
    allowed = _SEVERAL[side]
    if kind not in allowed:
        return (
            f"type {kind} cannot share the side with other memories "
            f"(use one of {list(allowed)})"
        )
    if seg.get("on_bus") is not True:
        return "needs on_bus: true, as every segment of several"
    misplaced = _first_only_problem(seg, side, index)
    if misplaced is not None:
        return misplaced
    size = evaluate(seg["size"])
    if size <= 0 or size % PAGE:
        return f"size must be a multiple of {PAGE} bytes"
    wrong = [
        f"{key} is only valid with type {' or '.join(only)}"
        for key, only in _ONLY_OF.items()
        if key in seg and kind not in only
    ]
    return wrong[0] if wrong else None


def _check_several(listed: list[dict[str, Any]], side: str) -> None:
    """Confere os limites de uma lista de várias memórias.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos, dois ou mais.
    side : str
        `instructions` ou `data`.

    Raises
    ------
    ValueError
        Se um segmento não puder estar na lista ou um chip se repetir.
    """
    for index, seg in enumerate(listed):
        problem = _several_problem(seg, side, index)
        if problem is not None:
            raise ValueError(f"memory.{side}[{index}] {problem}")
    kinds = [seg["type"] for seg in listed]
    for chip in _CHIPS:
        if kinds.count(chip) > 1:
            raise ValueError(
                f"memory.{side} has two segments of type {chip}: "
                "the board has one such chip"
            )


def _placed(
    listed: list[dict[str, Any]], start: int | None
) -> list[dict[str, Any]]:
    """Calcula as bases que o arquivo omite.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos.
    start : int or None
        Onde o primeiro começa sem `base`.

    Returns
    -------
    list of dict of {str: Any}
        Os segmentos, todos com `base`.

    Raises
    ------
    ValueError
        Se a primeira base faltar e não houver de onde tirá-la.
    """
    placed: list[dict[str, Any]] = []
    for seg in listed:
        if "base" in seg:
            placed.append(seg)
        elif start is None:
            raise ValueError("memory.instructions.base is required")
        else:
            placed.append({"type": seg["type"], "base": start, **seg})
        start = evaluate(placed[-1]["base"]) + evaluate(seg["size"])
    return placed


def read_segments(
    raw: Any, side: str, start: int | None = None
) -> list[dict[str, Any]]:
    """Lê a lista de segmentos de um lado.

    Parameters
    ----------
    raw : Any
        O valor de `memory.instructions` ou de `memory.data`.
    side : str
        `instructions` ou `data`.
    start : int or None, optional
        Onde começa a primeira memória de instruções sem `base`: o fim
        da BOOT_MEMORY.

    Returns
    -------
    list of dict of {str: Any}
        Os segmentos, na ordem do arquivo, com a `base` calculada nos
        que a omitem.

    Raises
    ------
    ValueError
        Se o valor não for uma lista, estiver vazia ou um segmento não
        valer.
    """
    where = f"memory.{side}"
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a list of segments")
    items = cast("list[Any]", raw)
    if not items:
        raise ValueError(f"{where} needs one segment")
    listed = [_segment(item, side, index) for index, item in enumerate(items)]
    if len(listed) > 1:
        _check_several(listed, side)
    return _placed(listed, start if side == "instructions" else None)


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
