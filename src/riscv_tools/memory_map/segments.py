"""Os segmentos de um lado da memória e o envelope deles.

`memory.instructions` e `memory.data` são listas de segmentos, um por
memória. O resto do `riscv-tools` enxerga cada lado como uma só faixa de
endereços, o envelope, de onde saem as regiões `FLASH` e `RAM`. A
plataforma lida guarda as duas listas em `SEGMENTS_KEY`, com os nomes
`instructions` e `data`.

Os dois lados aceitam várias memórias, atrás de decodificadores de
faixas no topo da placa.

- Os tipos das instruções no barramento são `emulated`, `flash` (o
  chip NOR), `sdram` e `sram`; os dos dados são `emulated`, `sdram`,
  `sram` e `onchip`. Há no máximo um de cada chip por lado, porque cada
  chip existe uma vez na placa.
- Um `onchip` entre várias memórias de dados (`on_bus: false`) é um
  bloco do FPGA atrás do mesmo decodificador, sem espera.
- A primeira de instruções pode ficar dentro do núcleo (`onchip`,
  `on_bus: false`); as demais ficam no barramento (`on_bus: true`).
- Nas instruções a primeira começa onde a BOOT_MEMORY termina e as
  demais têm a base livre, sem sobreposição, múltipla de 1 KiB. A `base`
  omitida cola o segmento no anterior da lista e o `size` é múltiplo de
  4 KiB. Depois de uma primeira dentro do núcleo, nenhuma começa antes
  do fim da janela direta (ver `riscv_tools.memory_map.direct`), e é lá
  que cola a base omitida.
- Nos dados toda memória tem a `base` livre, na ordem que o arquivo
  quiser, sem sobreposição, múltipla de 1 KiB, e o que fica entre duas
  é um buraco (lê zero, a escrita é descartada). A `base` omitida cola
  a memória no fim da anterior da lista; a da primeira, omitida, vale
  `DATA_BASE` ou, se as instruções passam dele, o próximo MiB depois
  delas. O envelope vai da menor base ao maior fim.
- Um só segmento de cada lado declara `cache`, a única cache dele: o
  primeiro que está no barramento (nos dados, o primeiro que não é
  `onchip`). O `fetch`, na primeira memória de
  dados, vale para todas.
- O boot e os bancos A e B ficam na primeira memória de instruções, e
  as palavras do hospedeiro e a pilha na memória de dados de maior
  endereço (a última, quando as memórias estão em ordem).

A primeira memória de instruções, uma só ou várias, começa onde a
BOOT_MEMORY termina, porque o SoC conta a memória de instruções a partir
dali: um buraco entre as duas é recusado. Com os bancos A e B ela também
pode começar no setor seguinte, que é a base calculada, porque um banco
conta os setores a partir do começo do chip.
"""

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
    "storage",
)
# Onde o FPGA guarda uma memória emulada: em blocos de RAM (o padrão)
# ou em lógica (LUT ou MLAB).
STORAGES = ("block", "lut")
# Os tipos que o FPGA guarda em blocos ou em lógica: os chips da placa
# não escolhem.
_STORED = ("emulated", "onchip")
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
# A granularidade das faixas do decodificador.
KIB = 1024
MIB = 1024 * KIB
# Onde a primeira memória de dados sem `base` começa, quando as
# instruções terminam antes.
DATA_BASE = 0x40000000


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
        A memória de instruções é dividida nos bancos A e B.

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
        A memória de instruções é dividida nos bancos A e B.

    Returns
    -------
    int
        O primeiro múltiplo de 1 KiB a partir de `boot_end`, a unidade
        em que o SoC conta a base; com bancos, o primeiro múltiplo do
        setor da memória de instruções.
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
        `type` ou `size`.
    """
    for old in ("kind", "exec", "external", "backend", "device"):
        if old in seg:
            raise ValueError(
                f"{where}.{old} no longer exists: use `type` and `on_bus`"
            )
    extra = sorted(str(key) for key in seg if key not in _SEGMENT_KEYS)
    if extra:
        raise ValueError(f"{where} has unknown keys {extra}")
    missing = [key for key in ("type", "size") if key not in seg]
    if missing:
        raise ValueError(f"{where}.{missing[0]} is required")


def _check_storage(seg: dict[str, Any], where: str) -> None:
    """Confere o `storage` de um segmento.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    where : str
        `memory.instructions` ou `memory.data`, para a mensagem.

    Raises
    ------
    ValueError
        Se o segmento for um chip da placa ou o valor não existir.
    """
    if "storage" not in seg:
        return
    if seg["type"] not in _STORED:
        raise ValueError(
            f"{where}.storage is only valid with type emulated or onchip"
        )
    if seg["storage"] not in STORAGES:
        raise ValueError(
            f"{where}.storage {seg['storage']!r} must be one of "
            f"{list(STORAGES)}"
        )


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
    _check_storage(seg, where)
    if side == "data" and seg["type"] == "flash":
        raise ValueError(
            "memory.data.type flash is not allowed: flash is not data "
            "memory, the CPU does not write it by ordinary access"
        )
    return seg


def _first_only_problem(
    seg: dict[str, Any], side: str, index: int, cached: int
) -> str | None:
    """Diz que chave do lado um segmento escreveu fora do lugar.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    side : str
        `instructions` ou `data`.
    index : int
        A posição na lista.
    cached : int
        A posição do segmento que declara a cache.

    Returns
    -------
    str or None
        O problema, ou None.
    """
    if index != cached and "cache" in seg:
        where = "the first segment"
        if cached:
            where = f"segment {cached}, the first on the bus"
        return (
            f"has a cache: the side has one {_CACHE_NAME[side]} cache, "
            f"declared in {where}"
        )
    if index and "fetch" in seg:
        return "has fetch: declare it in the first segment, for the side"
    if side == "data" and "sector_bytes" in seg:
        return "has sector_bytes, which only an instruction memory has"
    return None


def _block_problem(
    seg: dict[str, Any], side: str, index: int, cached: int
) -> str | None:
    """Diz o que não vale num `onchip` que não é a primeira instrução.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    side : str
        `instructions` ou `data`.
    index : int
        A posição na lista.
    cached : int
        A posição do segmento que declara a cache.

    Returns
    -------
    str or None
        O problema, ou None: nos dados ele é um bloco do FPGA atrás do
        decodificador, sem espera.
    """
    if side == "instructions":
        if index == 0:
            return "is inside the core: write on_bus: false"
        return "is inside the core: only the first memory can be there"
    if seg.get("on_bus") is not False:
        return "is a block of the FPGA: write on_bus: false"
    return _first_only_problem(seg, side, index, cached)


def _bus_problem(
    seg: dict[str, Any], side: str, index: int, cached: int
) -> str | None:
    """Diz o que falta a um segmento do barramento numa lista de vários.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    side : str
        `instructions` ou `data`.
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
        return _block_problem(seg, side, index, cached)
    allowed = _SEVERAL[side]
    if kind not in allowed:
        return (
            f"type {kind} cannot share the side with other memories "
            f"(use one of {list(allowed)})"
        )
    if seg.get("on_bus") is not True:
        return "needs on_bus: true, as every memory on the bus"
    return _first_only_problem(seg, side, index, cached)


def _path_problem(
    seg: dict[str, Any], side: str, index: int, cached: int
) -> str | None:
    """Diz o que não vale no caminho até um segmento de vários.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento, com as chaves já conferidas.
    side : str
        `instructions` ou `data`.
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
    if side == "data" or index or not is_direct(seg):
        return _bus_problem(seg, side, index, cached)
    if "cache" in seg:
        return (
            "has a cache: a memory inside the core is read directly; "
            "declare the cache in segment 1"
        )
    return None


def _several_problem(
    seg: dict[str, Any], side: str, index: int, cached: int
) -> str | None:
    """Diz por que um segmento não pode estar numa lista de vários.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento, com as chaves já conferidas.
    side : str
        `instructions` ou `data`.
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
    problem = _path_problem(seg, side, index, cached)
    if problem is not None:
        return problem
    size = evaluate(seg["size"])
    if size <= 0 or size % PAGE:
        return f"size must be a multiple of {PAGE} bytes"
    wrong = [
        f"{key} is only valid with type {' or '.join(only)}"
        for key, only in _ONLY_OF.items()
        if key in seg and kind not in only
    ]
    return wrong[0] if wrong else None


def _check_places(listed: list[dict[str, Any]], side: str) -> None:
    """Confere que as várias memórias não se sobrepõem.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos, todos com `base`.
    side : str
        `instructions` ou `data`.

    Raises
    ------
    ValueError
        Se uma base não for múltipla de 1 KiB, dois segmentos se
        sobrepuserem ou, nas instruções, um começar antes do primeiro.
        Uma primeira memória de instruções dentro do núcleo ocupa até o
        fim da janela direta.
    """
    spans = [(evaluate(s["base"]), evaluate(s["size"])) for s in listed]
    if side == "instructions" and is_direct(listed[0]):
        base, size = spans[0]
        spans[0] = (base, window_end(base + size) - base)
    for index, (base, size) in enumerate(spans):
        where = f"memory.{side}[{index}]"
        if base % KIB:
            raise ValueError(f"{where}.base must be a multiple of {KIB}")
        if side == "instructions" and base < spans[0][0]:
            raise ValueError(f"{where} starts before the first segment")
        _check_apart(where, side, (base, size), spans[:index])


def _check_apart(
    where: str,
    side: str,
    span: tuple[int, int],
    others: list[tuple[int, int]],
) -> None:
    """Confere que uma memória não se sobrepõe às que vêm antes dela."""
    base, size = span
    for other, (start, length) in enumerate(others):
        if base < start + length and start < base + size:
            raise ValueError(f"{where} overlaps memory.{side}[{other}]")


def _cached_index(listed: list[dict[str, Any]], side: str) -> int:
    """Dá a posição do segmento que declara a cache do lado."""
    if side == "instructions":
        return int(is_direct(listed[0]))
    # Nos dados, o primeiro que não é um bloco `onchip`.
    kinds = (i for i, s in enumerate(listed) if s["type"] != DIRECT_TYPE)
    return next(kinds, 0)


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
    cached = _cached_index(listed, side)
    for index, seg in enumerate(listed):
        problem = _several_problem(seg, side, index, cached)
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
    listed: list[dict[str, Any]],
    start: int | None,
    side: str,
    direct: bool = False,
) -> list[dict[str, Any]]:
    """Calcula as bases que o arquivo omite.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos.
    start : int or None
        Onde o primeiro começa sem `base`.
    side : str
        `instructions` ou `data`, para a mensagem.
    direct : bool, optional
        São as instruções, em que a seguinte a uma primeira dentro do
        núcleo cola no fim da janela direta.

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
            raise ValueError(f"memory.{side}.base is required")
        else:
            placed.append({"type": seg["type"], "base": start, **seg})
        start = evaluate(placed[-1]["base"]) + evaluate(seg["size"])
        if direct and len(placed) == 1 and is_direct(seg):
            start = window_end(start)
    return placed


def data_start(code_end: int | None) -> int | None:
    """Dá onde a primeira memória de dados sem `base` começa.

    Parameters
    ----------
    code_end : int or None
        O primeiro byte depois das instruções, ou None sem elas.

    Returns
    -------
    int or None
        `DATA_BASE` quando as instruções terminam antes dele; senão o
        próximo múltiplo de 1 MiB depois delas. None sem instruções.
    """
    if code_end is None:
        return None
    return max(DATA_BASE, _aligned(code_end, MIB))


def read_segments(
    raw: Any,
    side: str,
    boot_end: int | None = None,
    banked: bool = False,
    code_end: int | None = None,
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
        A memória de instruções é dividida nos bancos A e B.
    code_end : int or None, optional
        O primeiro byte depois das instruções, de onde sai a base da
        primeira memória de dados que a omite (ver `data_start`).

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
    if side == "data":
        placed = _placed(listed, data_start(code_end), side)
    elif boot_end is None:
        placed = _placed(listed, None, side, direct=True)
    else:
        start = instructions_start(boot_end, banked)
        placed = _placed(listed, start, side, direct=True)
        _check_glued(evaluate(placed[0]["base"]), boot_end, banked)
    if len(placed) > 1:
        _check_places(placed, side)
    return placed


def envelope(listed: list[dict[str, Any]], side: str) -> dict[str, Any]:
    """Dá a faixa de endereços que os segmentos de um lado ocupam.

    Com um só segmento, o envelope repete o `base`, o `size` e o
    `offset` como foram escritos. Com vários, não há `offset`, que
    pertence a cada chip, e o `size` vai até o fim do segmento mais
    alto, com os buracos entre eles. Nas instruções o `base` é o do
    primeiro; nos dados é o da memória de menor endereço.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos, pelo menos um, todos com `base`.
    side : str
        `instructions` ou `data`.

    Returns
    -------
    dict of {str: Any}
        `base`, `size` e, com um só segmento que o tenha, `offset`.
    """
    first = listed[0]
    if len(listed) == 1:
        keys = ("base", "size", "offset")
        return {key: first[key] for key in keys if key in first}
    spans = [(evaluate(s["base"]), evaluate(s["size"])) for s in listed]
    if side == "data":
        first = min(listed, key=lambda s: evaluate(s["base"]))
    start = evaluate(first["base"])
    end = max(base + size for base, size in spans)
    return {"base": first["base"], "size": end - start}
