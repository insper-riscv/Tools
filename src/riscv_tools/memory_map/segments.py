"""Os segmentos de um lado da memória e o envelope deles.

`memory.instructions` e `memory.data` são listas de segmentos, um por
memória. O resto do `riscv-tools` enxerga cada lado como uma só faixa de
endereços, o envelope, de onde saem as regiões `FLASH` e `RAM`. A
plataforma lida guarda as duas listas em `SEGMENTS_KEY`, com os nomes
`instructions` e `data`.

As instruções aceitam várias memórias, só de leitura e atrás de um
decodificador de faixas no topo da placa; os dados têm uma só.

- Os tipos são `emulated`, `flash` (o chip NOR) e `sdram`, no máximo um
  `flash` e um `sdram`, porque cada chip existe uma vez na placa.
- A primeira pode ficar dentro do núcleo (`onchip`, `on_bus: false`);
  as demais ficam no barramento (`on_bus: true`).
- As demais têm a base livre, sem sobreposição, em qualquer ordem; a
  `base` omitida cola o segmento no anterior da lista. A `base` é
  múltipla de 1 KiB e o `size`, de 4 KiB. Depois de uma primeira dentro
  do núcleo, nenhuma começa antes do fim da janela direta (ver
  `riscv_tools.memory_map.direct`), e é lá que cola a base omitida.
- Um só segmento declara `cache`, a única cache de instruções: o
  primeiro que está no barramento.
- O boot e os bancos A e B ficam no primeiro segmento.

A primeira memória de instruções, uma só ou várias, começa onde a
BOOT_MEMORY termina, porque o SoC conta a FLASH a partir dali: um
buraco entre as duas é recusado. Com os bancos A e B ela também pode
começar no setor seguinte, que é a base calculada, porque um banco
conta os setores a partir do começo do chip.
"""

from itertools import pairwise
from typing import Any, cast

from riscv_tools.flash_image import SECTOR_SIZE
from riscv_tools.memory_map.direct import (
    DIRECT_TYPE,
    is_direct,
    window_end,
)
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
# Os tipos que o decodificador de faixas junta; os dois últimos são um
# chip da placa.
_SEVERAL = ("emulated", "flash", "sdram")
_CHIPS = ("flash", "sdram")
# Chaves que só um tipo de segmento entende.
_ONLY_OF = {
    "latency": "emulated",
    "sector_bytes": "emulated",
    "offset": "sdram",
}
PAGE = 4096
# A granularidade das faixas do decodificador.
KIB = 1024


def _check_glued(base: int, boot_end: int, banked: bool) -> None:
    """Recusa um buraco entre a BOOT_MEMORY e a primeira memória.

    Uma base abaixo do fim da BOOT_MEMORY é uma sobreposição, que a
    conferência do mapa recusa.

    Parameters
    ----------
    base : int
        A base escrita na primeira memória de instruções.
    boot_end : int
        O primeiro byte depois da BOOT_MEMORY.
    banked : bool
        A FLASH é dividida nos bancos A e B.

    Raises
    ------
    ValueError
        Se a base deixa um buraco.
    """
    allowed = instructions_start(boot_end, banked)
    if base > boot_end and base not in (_aligned(boot_end, KIB), allowed):
        raise ValueError(
            f"memory.instructions[0].base must be {allowed:#x}, right after "
            "the boot memory; leave it out to have it computed"
        )


def _aligned(address: int, step: int) -> int:
    """Dá o primeiro múltiplo de `step` a partir de um endereço."""
    return -(-address // step) * step


def instructions_start(boot_end: int, banked: bool) -> int:
    """Dá onde a primeira memória de instruções sem `base` começa.

    Parameters
    ----------
    boot_end : int
        O primeiro byte depois da BOOT_MEMORY.
    banked : bool
        A FLASH é dividida nos bancos A e B.

    Returns
    -------
    int
        O primeiro múltiplo de 1 KiB a partir de `boot_end`, a unidade
        em que o SoC conta a base; com bancos, o primeiro múltiplo do
        setor da FLASH.
    """
    return _aligned(boot_end, SECTOR_SIZE if banked else KIB)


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
        `type` ou `size`, ou, nos dados, `base`.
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
    if where == "memory.data":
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


def _bus_problem(seg: dict[str, Any], index: int, cached: int) -> str | None:
    """Diz o que falta a um segmento do barramento numa lista de vários.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    index : int
        A posição na lista.
    cached : int
        A posição do segmento que declara a cache.

    Returns
    -------
    str or None
        O problema, ou None.
    """
    kind = seg["type"]
    if kind == DIRECT_TYPE:
        if index == 0:
            return "is inside the core: write on_bus: false"
        return "is inside the core: only the first memory can be there"
    if kind not in _SEVERAL:
        return (
            f"type {kind} cannot share the side with other memories "
            f"(use one of {list(_SEVERAL)})"
        )
    if seg.get("on_bus") is not True:
        return "needs on_bus: true, as every memory on the bus"
    if index != cached and "cache" in seg:
        return (
            "has a cache: the side has one instruction cache, declared "
            f"in segment {cached}, the first on the bus"
        )
    return None


def _path_problem(seg: dict[str, Any], index: int, cached: int) -> str | None:
    """Diz o que não vale no caminho até um segmento de vários.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento, com as chaves já conferidas.
    index : int
        A posição na lista.
    cached : int
        A posição do segmento que declara a cache.

    Returns
    -------
    str or None
        O problema da memória dentro do núcleo ou da no barramento, ou
        None.
    """
    if index or not is_direct(seg):
        return _bus_problem(seg, index, cached)
    if "cache" in seg:
        return (
            "has a cache: a memory inside the core is read directly; "
            "declare the cache in segment 1"
        )
    return None


def _several_problem(
    seg: dict[str, Any], index: int, cached: int
) -> str | None:
    """Diz por que um segmento não pode estar numa lista de vários.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento, com as chaves já conferidas.
    index : int
        A posição na lista.
    cached : int
        A posição do segmento que declara a cache.

    Returns
    -------
    str or None
        O problema, ou None.
    """
    kind = seg["type"]
    problem = _path_problem(seg, index, cached)
    if problem is not None:
        return problem
    size = evaluate(seg["size"])
    if size <= 0 or size % PAGE:
        return f"size must be a multiple of {PAGE} bytes"
    wrong = [
        f"{key} is only valid with type {only}"
        for key, only in _ONLY_OF.items()
        if key in seg and kind != only
    ]
    return wrong[0] if wrong else None


def _check_places(listed: list[dict[str, Any]]) -> None:
    """Confere que as várias memórias não se sobrepõem.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos, todos com `base`, o primeiro no começo.

    Raises
    ------
    ValueError
        Se uma base não for múltipla de 1 KiB, um segmento começar antes
        do primeiro ou dois se sobrepuserem. Uma primeira memória dentro
        do núcleo ocupa até o fim da janela direta.
    """
    spans = [(evaluate(s["base"]), evaluate(s["size"])) for s in listed]
    if is_direct(listed[0]):
        base, size = spans[0]
        spans[0] = (base, window_end(base + size) - base)
    for index, (base, size) in enumerate(spans):
        where = f"memory.instructions[{index}]"
        if base % KIB:
            raise ValueError(f"{where}.base must be a multiple of {KIB}")
        if base < spans[0][0]:
            raise ValueError(f"{where} starts before the first segment")
        _check_apart(where, (base, size), spans[:index])


def _check_apart(
    where: str, span: tuple[int, int], others: list[tuple[int, int]]
) -> None:
    """Confere que uma memória não se sobrepõe às que vêm antes dela."""
    base, size = span
    for other, (start, length) in enumerate(others):
        if base < start + length and start < base + size:
            raise ValueError(f"{where} overlaps memory.instructions[{other}]")


def _check_several(listed: list[dict[str, Any]]) -> None:
    """Confere os limites de uma lista de várias memórias de instrução.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos, dois ou mais.

    Raises
    ------
    ValueError
        Se um segmento não puder estar na lista ou um chip se repetir.
    """
    cached = 1 if is_direct(listed[0]) else 0
    for index, seg in enumerate(listed):
        problem = _several_problem(seg, index, cached)
        if problem is not None:
            raise ValueError(f"memory.instructions[{index}] {problem}")
    kinds = [seg["type"] for seg in listed]
    for chip in _CHIPS:
        if kinds.count(chip) > 1:
            raise ValueError(
                f"memory.instructions has two segments of type {chip}: "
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
        if len(placed) == 1 and is_direct(seg):
            start = window_end(start)
    return placed


def read_segments(
    raw: Any, side: str, boot_end: int | None = None, banked: bool = False
) -> list[dict[str, Any]]:
    """Lê a lista de segmentos de um lado.

    Parameters
    ----------
    raw : Any
        O valor de `memory.instructions` ou de `memory.data`.
    side : str
        `instructions` ou `data`.
    boot_end : int or None, optional
        O primeiro byte depois da BOOT_MEMORY, de onde sai a base da
        primeira memória de instruções.
    banked : bool, optional
        A FLASH é dividida nos bancos A e B.

    Returns
    -------
    list of dict of {str: Any}
        Os segmentos, na ordem do arquivo, com a `base` calculada nas
        instruções que a omitem.

    Raises
    ------
    ValueError
        Se o valor não for uma lista, estiver vazia, os dados tiverem
        mais de um segmento ou um deles não valer.
    """
    where = f"memory.{side}"
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a list of segments")
    items = cast("list[Any]", raw)
    if not items:
        raise ValueError(f"{where} needs one segment")
    if side == "data" and len(items) > 1:
        raise ValueError(f"{where}: vários segmentos ainda não são suportados")
    listed = [_segment(item, side, index) for index, item in enumerate(items)]
    if side == "data":
        return listed
    if len(listed) > 1:
        _check_several(listed)
    if boot_end is None:
        placed = _placed(listed, None)
    else:
        placed = _placed(listed, instructions_start(boot_end, banked))
        _check_glued(evaluate(placed[0]["base"]), boot_end, banked)
    if len(placed) > 1:
        _check_places(placed)
    return placed


def envelope(listed: list[dict[str, Any]], side: str) -> dict[str, Any]:
    """Dá a faixa de endereços que os segmentos de um lado ocupam.

    Com um só segmento, o envelope repete o `base`, o `size` e o
    `offset` como foram escritos. Com vários, o `base` é o do primeiro e
    não há `offset`, que pertence a cada chip. Nas instruções o `size`
    vai até o fim do segmento mais alto, com os buracos entre eles; nos
    dados os segmentos têm de estar em endereços seguidos.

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
    if side == "instructions":
        end = max(base + size for base, size in spans)
        return {"base": first["base"], "size": end - spans[0][0]}
    for index, (before, after) in enumerate(pairwise(spans), start=1):
        end = before[0] + before[1]
        if after[0] != end:
            raise ValueError(
                f"memory.{side}[{index}].base must be {end:#x}, where the "
                "segment before it ends"
            )
    return {"base": first["base"], "size": sum(size for _, size in spans)}
