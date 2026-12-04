"""As regras dos blocos de GPIO e de display de sete segmentos.

Eles usam os papéis de `io` da placa: o bloco vai quando a placa nova
tem os papéis, com os pinos dela.
"""

from typing import Any, cast

from riscv_tools.board_schema import Board, role_count
from riscv_tools.migrate.context import Context
from riscv_tools.migrate.draft import Draft
from riscv_tools.migrate.pending import Option, Pending, keep

GROUP_KINDS = ("gpio", "seg_display")
Block = dict[str, Any]


def _roles(block: Block) -> list[str]:
    """Lista os papéis de um bloco."""
    if block.get("kind") == "seg_display":
        return ["display"]
    listed: Any = block.get("roles") or [block.get("role")]
    return [str(role) for role in cast("list[Any]", listed)]


def _count(board: Board, roles: list[str]) -> int | None:
    """Conta os pinos dos papéis; None quando a placa não tem um."""
    if any(role not in board.io for role in roles):
        return None
    return sum(role_count(board.io[role]) for role in roles)


def _listed_groups(block: Block) -> list[list[int]]:
    """Dá os grupos escritos um a um; vazio num atalho."""
    groups: Any = block.get("groups")
    if not isinstance(groups, list):
        return []
    return [
        [int(pin) for pin in cast("list[Any]", group)]
        for group in cast("list[Any]", groups)
        if isinstance(group, list)
    ]


def _missing(context: Context, draft: Draft, name: str, block: Block) -> None:
    """Tira o bloco cujo papel a placa nova não tem."""
    absent = [r for r in _roles(block) if r not in context.board.io]
    draft.remove_peripheral(name)
    draft.add(
        Pending(
            "peripheral_missing",
            f"peripheral {name} ({block.get('kind')}) uses the "
            f"{', '.join(absent)} of the board, which {context.board.board} "
            "does not have; it was removed. Code that uses it must change",
            ("peripherals", name),
            options=(Option("remove", "leave it removed"),),
        )
    )


def _out_of_range(
    context: Context, draft: Draft, name: str, count: int
) -> None:
    """Trata os pinos escolhidos que a placa nova não tem."""
    block = cast("Block", draft.value("peripherals", name))
    groups = _listed_groups(block)
    if all(pin < count for group in groups for pin in group):
        return
    kept = [[p for p in group if p < count] for group in groups]
    kept = [group for group in kept if group] or [list(range(min(count, 8)))]
    draft.set(("peripherals", name, "groups"), kept)
    draft.add(
        Pending(
            "peripheral_pins",
            f"peripheral {name} had the pin groups {groups}, and board "
            f"{context.board.board} has only {count} pins there; the new "
            f"project has {kept}. Confirm or choose the pins",
            ("peripherals", name, "groups"),
            options=(keep(f"keep {kept}"),),
        )
    )


def _changed_count(
    context: Context, draft: Draft, name: str, counts: tuple[int, int]
) -> None:
    """Avisa que o número de pinos do bloco mudou."""
    before, after = counts
    if before == after:
        return
    draft.add(
        Pending(
            "peripheral_width",
            f"peripheral {name} had {before} pins and has {after} on board "
            f"{context.board.board}",
            ("peripherals", name),
            "warning" if after < before else "note",
            (keep("keep the pins of the board"),),
            "width",
        )
    )


def adapt_block(
    context: Context, draft: Draft, name: str, block: Block
) -> None:
    """Leva um bloco de GPIO ou de display.

    Parameters
    ----------
    context : Context
        As placas.
    draft : Draft
        O documento em montagem.
    name : str
        O periférico.
    block : dict of {str: Any}
        O bloco dele no original.
    """
    after = _count(context.board, _roles(block))
    if after is None:
        _missing(context, draft, name, block)
        return
    if _listed_groups(block):
        _out_of_range(context, draft, name, after)
        return
    before = _count(context.source, _roles(block))
    _changed_count(context, draft, name, (before or after, after))
