"""As regras das memórias: o tipo, o tamanho e a divisão da SDRAM.

Nada é encolhido sem pendência: o projeto novo recebe um valor que a
placa aceita, e a pendência diz o que o original tinha.
"""

from typing import Any, cast

from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.migrate.context import CHIP_OF, Context
from riscv_tools.migrate.draft import Draft
from riscv_tools.migrate.pending import Option, Pending, Step, keep, setting
from riscv_tools.new_project.layout import size_text

SIDES = ("instructions", "data")
_BLOCKS = ("emulated", "onchip")
_BLOCK_BYTES = 16 * 1024
_PAGE = 4096
Segment = dict[str, Any]


def segments(draft: Draft, side: str) -> list[Segment]:
    """Lista as memórias de um lado."""
    listed: Any = draft.value("memory", side)
    return cast("list[Segment]", listed) if isinstance(listed, list) else []


def used_types(draft: Draft) -> set[str]:
    """Lista os tipos de memória que o projeto usa."""
    return {
        str(s.get("type")) for side in SIDES for s in segments(draft, side)
    }


def available(context: Context, side: str) -> list[str]:
    """Lista os tipos que a placa nova oferece a um lado."""
    found = ["emulated", "onchip"]
    wanted = (
        ("flash", "sdram", "sram")
        if side == "instructions"
        else ("sdram", "sram")
    )
    return found + [
        kind for kind in wanted if CHIP_OF[kind] in context.board.memories
    ]


def _held(context: Context, kind: str) -> bool:
    """Diz se a placa nova tem onde pôr uma memória deste tipo.

    Um tipo que o original usa num lado vale nele sempre que a placa
    nova tem o chip.
    """
    return kind in _BLOCKS or CHIP_OF.get(kind) in context.board.memories


def block_size(context: Context, side: str) -> int:
    """Dá o tamanho com que a placa começa uma memória na FPGA."""
    defaults = context.defaults
    if side == "instructions":
        return defaults.instr_bytes
    return (
        defaults.data_bytes if defaults.ram_kind in _BLOCKS else _BLOCK_BYTES
    )


def _fitting(context: Context, side: str, kind: str, wanted: int) -> int:
    """Dá o tamanho pedido, limitado ao que o tipo comporta."""
    if kind in _BLOCKS:
        return min(wanted, block_size(context, side))
    capacity = context.capacity(context.board, kind)
    return wanted if capacity is None else min(wanted, capacity)


def _retyped(
    context: Context, side: str, old: Segment, kind: str, size: int
) -> Segment:
    """Escreve uma memória em outro tipo."""
    dropped = ("latency", "sector_bytes", "storage", "offset", "fetch")
    new = {k: v for k, v in old.items() if k not in dropped}
    new |= {"type": kind, "size": size_text(size), "on_bus": kind != "onchip"}
    if kind == "onchip":
        new.pop("cache", None)
    memory = context.target.memory
    if kind == "emulated" and side == "instructions":
        new["latency"] = {
            "first": memory.first_latency,
            "next": memory.next_latency,
        }
        new["sector_bytes"] = memory.sector_bytes
    return new


def _halves(
    context: Context, code: Segment, data: Segment
) -> tuple[int, int, int]:
    """Divide a SDRAM entre as instruções e os dados.

    Os dados ficam no começo do chip e as instruções no topo, com no
    máximo metade dele.

    Returns
    -------
    tuple of (int, int, int)
        O tamanho das instruções, onde elas começam no chip e o tamanho
        dos dados.
    """
    chip = context.capacity(context.board, "sdram") or 0
    size = min(evaluate(code["size"]), chip // 2)
    offset = (chip - size) // _PAGE * _PAGE
    return size, offset, min(evaluate(data["size"]), offset)


def _parts(
    context: Context, side: str, new: Segment, other: Segment
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Dá o que muda no lado escolhido e no outro, numa SDRAM só."""
    code_first = side == SIDES[0]
    code, data = (new, other) if code_first else (other, new)
    size, offset, rest = _halves(context, code, data)
    code_part = {"size": size_text(size), "offset": f"0x{offset:08X}"}
    data_part = {"size": size_text(rest), "offset": 0}
    return (code_part, data_part) if code_first else (data_part, code_part)


def _sharing(
    context: Context, draft: Draft, side: str, new: Segment
) -> tuple[Segment, list[dict[str, Any]], str]:
    """Acerta a opção que põe os dois lados na mesma SDRAM.

    Returns
    -------
    tuple of (dict, list of dict, str)
        A memória com o deslocamento, as mudanças do outro lado e o que
        a opção faz com ele.
    """
    other = SIDES[1 - SIDES.index(side)]
    found = [
        (index, segment)
        for index, segment in enumerate(segments(draft, other))
        if segment.get("type") == "sdram"
    ]
    if new["type"] != "sdram" or not found:
        return new, [], ""
    index, segment = found[0]
    mine, theirs = _parts(context, side, new, segment)
    changes = [
        setting(("memory", other, index, key), value)
        for key, value in theirs.items()
    ]
    return new | mine, changes, f", {other} with {theirs['size']}"


def _type_option(
    context: Context, draft: Draft, path: tuple[Step, ...], new: Segment
) -> Option:
    """Dá a opção de trocar a memória por outra."""
    new, others, note = _sharing(context, draft, str(path[1]), new)
    changes = [setting(path, new), *others]
    clock = context.target.clocks.get("mem")
    if new["type"] in CHIP_OF and clock is not None:
        changes.append(setting(("clocks", "mem"), {"mhz": clock.mhz}))
    return Option(
        str(new["type"]),
        f"use {new['type']} of {new['size']}{note}",
        tuple(changes),
    )


def _retype(context: Context, draft: Draft, side: str, index: int) -> Segment:
    """Troca o tipo que a placa nova não tem e devolve o original."""
    old = segments(draft, side)[index]
    defaults = context.defaults
    chosen = defaults.rom_kind if side == "instructions" else defaults.ram_kind
    size = _fitting(context, side, chosen, evaluate(old["size"]))
    draft.set(
        ("memory", side, index),
        _retyped(context, side, old, chosen, size),
    )
    return old


def _type_pending(
    context: Context, draft: Draft, side: str, index: int, old: Segment
) -> None:
    """Abre a pendência de um tipo trocado, com as outras escolhas."""
    kind = str(old["type"])
    wanted = evaluate(old["size"])
    now = segments(draft, side)[index]
    path: tuple[Step, ...] = ("memory", side, index)
    others = tuple(
        _type_option(
            context,
            draft,
            path,
            _retyped(
                context, side, old, name, _fitting(context, side, name, wanted)
            ),
        )
        for name in available(context, side)
        if name != now["type"]
    )
    chip = context.chip_name(context.source, kind)
    chosen = f"{now['type']} of {now['size']}"
    draft.add(
        Pending(
            "memory_type",
            f"the {side} memory was {kind} ({chip}) of {old['size']}, and "
            f"board {context.board.board} has no {CHIP_OF.get(kind, kind)}; "
            f"the new project uses {chosen}. Choose the type",
            (*path, "type"),
            options=(keep(f"keep {chosen}"), *others),
        )
    )


def _size_pending(
    context: Context,
    side: str,
    index: int,
    sizes: tuple[str, int],
    reason: str,
) -> Pending:
    """Descreve um tamanho que não coube.

    Parameters
    ----------
    context : Context
        As placas.
    side : str
        `instructions` ou `data`.
    index : int
        A posição da memória no lado.
    sizes : tuple of (str, int)
        O tamanho original, como escrito, e o que ficou, em bytes.
    reason : str
        Por que não coube.

    Returns
    -------
    Pending
        A pendência, com as opções de manter e de usar a metade.
    """
    before, after = sizes
    path: tuple[Step, ...] = ("memory", side, index, "size")
    half = after // 2 // _PAGE * _PAGE
    options = [keep(f"keep {size_text(after)}")]
    if half >= 2 * _PAGE and half % (2 * _PAGE) == 0:
        options.append(
            Option(
                "half",
                f"use {size_text(half)}",
                (setting(path, size_text(half)),),
            )
        )
    return Pending(
        "memory_size",
        f"the {side} memory had {before}, which does not fit on board "
        f"{context.board.board} ({reason}); the new project has "
        f"{size_text(after)}. Confirm or choose another size",
        path,
        options=tuple(options),
    )


def cut(
    context: Context,
    draft: Draft,
    place: tuple[str, int],
    size: int,
    reason: str,
) -> None:
    """Reduz uma memória e abre a pendência do tamanho.

    Parameters
    ----------
    context : Context
        As placas.
    draft : Draft
        O documento em montagem.
    place : tuple of (str, int)
        O lado e a posição da memória.
    size : int
        O tamanho que fica, em bytes.
    reason : str
        Por que o original não cabe.
    """
    side, index = place
    before = str(segments(draft, side)[index]["size"])
    draft.set(("memory", side, index, "size"), size_text(size))
    draft.add(_size_pending(context, side, index, (before, size), reason))


def _too_big(context: Context, draft: Draft, side: str, index: int) -> None:
    """Reduz uma memória maior que o chip da placa nova."""
    segment = segments(draft, side)[index]
    kind = str(segment["type"])
    capacity = context.capacity(context.board, kind)
    if capacity is None or evaluate(segment["size"]) <= capacity:
        return
    chip = context.chip_name(context.board, kind)
    reason = f"{chip} holds {size_text(capacity)}"
    cut(context, draft, (side, index), capacity, reason)


def _may_grow(context: Context, draft: Draft) -> None:
    """Avisa que a memória de dados pode crescer na placa nova."""
    listed = segments(draft, "data")
    if len(listed) != 1:
        return
    kind = str(listed[0]["type"])
    old = context.capacity(context.source, kind)
    new = context.capacity(context.board, kind)
    size = evaluate(listed[0]["size"])
    if old is None or new is None or size != old or new <= size:
        return
    path: tuple[Step, ...] = ("memory", "data", 0, "size")
    grow = Option(
        "all", f"use {size_text(new)}", (setting(path, size_text(new)),)
    )
    draft.add(
        Pending(
            "memory_grow",
            f"the data memory keeps {size_text(size)}; board "
            f"{context.board.board} has {size_text(new)}",
            path,
            "note",
            (keep(f"keep {size_text(size)}"), grow),
        )
    )


def _sdram_places(draft: Draft) -> dict[str, tuple[int, Segment]]:
    """Acha a memória de cada lado que está na SDRAM."""
    return {
        side: (index, segment)
        for side in SIDES
        for index, segment in enumerate(segments(draft, side))
        if segment.get("type") == "sdram"
    }


def _needs_split(places: dict[str, tuple[int, Segment]], chip: int) -> bool:
    """Diz se as memórias na SDRAM não cabem ou não se separam."""
    found = [segment for _, segment in places.values()]
    if any("offset" not in s for s in found):
        return True
    ends = [evaluate(s["offset"]) + evaluate(s["size"]) for s in found]
    return sum(evaluate(s["size"]) for s in found) > chip or max(ends) > chip


def _split(context: Context, draft: Draft) -> None:
    """Refaz a divisão da SDRAM quando ela não vale no chip novo."""
    places = _sdram_places(draft)
    chip = context.capacity(context.board, "sdram")
    if len(places) != len(SIDES) or chip is None:
        return
    if not _needs_split(places, chip):
        return
    code_at, code = places["instructions"]
    data_at, data = places["data"]
    size, offset, rest = _halves(context, code, data)
    code_path = ("memory", "instructions", code_at)
    draft.set((*code_path, "size"), size_text(size))
    draft.set((*code_path, "offset"), f"0x{offset:08X}")
    draft.set(("memory", "data", data_at, "offset"), 0)
    draft.set(("memory", "data", data_at, "size"), size_text(rest))
    draft.add(
        Pending(
            "sdram_split",
            f"instructions ({code['size']}) and data ({data['size']}) need "
            f"a split of the {size_text(chip)} SDRAM of board "
            f"{context.board.board}; the new project has {size_text(size)} "
            f"and {size_text(rest)}. Confirm or change the split",
            ("memory", "data", data_at, "size"),
            options=(keep(f"keep {size_text(size)} + {size_text(rest)}"),),
        )
    )


def adapt(context: Context, draft: Draft) -> None:
    """Leva as memórias para a placa nova.

    Parameters
    ----------
    context : Context
        As placas.
    draft : Draft
        O documento em montagem.
    """
    retyped = [
        (side, index, _retype(context, draft, side, index))
        for side in SIDES
        for index, segment in enumerate(segments(draft, side))
        if not _held(context, str(segment.get("type")))
    ]
    _split(context, draft)
    for side in SIDES:
        for index in range(len(segments(draft, side))):
            _too_big(context, draft, side, index)
    _may_grow(context, draft)
    # As opções partem das memórias como ficaram.
    for side, index, original in retyped:
        _type_pending(context, draft, side, index, original)
