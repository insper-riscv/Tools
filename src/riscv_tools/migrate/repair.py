"""Acerta a plataforma nova com o que a conferência dela apontar.

As regras da placa e da estimativa de recursos são as do `platform
check`; aqui só se decide o que ceder, sempre com uma pendência. O que
não se sabe ceder vira uma pendência com a mensagem da própria regra.
"""

from collections.abc import Callable

from riscv_tools.app_api.envelope import Problem
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.migrate.context import Context
from riscv_tools.migrate.draft import Draft
from riscv_tools.migrate.memories import (
    SIDES,
    block_size,
    cut,
    segments,
)
from riscv_tools.migrate.pending import Option, Pending, keep
from riscv_tools.migrate.peripherals import remove

Check = Callable[[str], tuple[Problem, ...]]
_ROUNDS = 8
_BLOCKS = ("emulated", "onchip")


def _shrink(context: Context, draft: Draft, problem: Problem) -> bool:
    """Reduz a maior memória da FPGA que passa do padrão da placa."""
    found = [
        (evaluate(segment["size"]), side, index)
        for side in SIDES
        for index, segment in enumerate(segments(draft, side))
        if segment.get("type") in _BLOCKS
        and evaluate(segment["size"]) > block_size(context, side)
    ]
    if not found:
        return False
    _, side, index = max(found)
    reason = problem.message.removeprefix("E ")
    cut(context, draft, (side, index), block_size(context, side), reason)
    return True


def _framebuffer(context: Context, draft: Draft, problem: Problem) -> bool:
    """Usa o framebuffer padrão quando o do projeto não cabe."""
    video = context.target.video
    wanted = {k: video[k] for k in ("fb_width", "fb_height") if k in video}
    if not wanted or all(
        draft.value("io", "video", k) == v for k, v in wanted.items()
    ):
        return False
    for name, value in wanted.items():
        draft.set(("io", "video", name), value)
    text = "x".join(str(v) for v in wanted.values())
    draft.add(
        Pending(
            "video_framebuffer",
            f"{problem.message}; the new project uses a framebuffer of {text}",
            ("io", "video"),
            options=(keep(f"keep {text}"),),
        )
    )
    return True


def _peripheral(_context: Context, draft: Draft, problem: Problem) -> bool:
    """Tira o periférico que a placa nova não liga por inteiro."""
    if len(problem.path) <= 1 or problem.path[0] != "peripherals":
        return False
    name = str(problem.path[1])
    if draft.value("peripherals", name) is None:
        return False
    remove(draft, name, problem.message.removeprefix("E "))
    return True


_Repair = Callable[[Context, Draft, Problem], bool]
_REPAIRS: dict[str, _Repair] = {
    "V11": _shrink,
    "V22": _framebuffer,
    "V23": _peripheral,
    "V24": _peripheral,
}


def _round(context: Context, draft: Draft, errors: list[Problem]) -> bool:
    """Cede o primeiro erro que se sabe resolver."""
    return any(
        (repair := _REPAIRS.get(item.code)) is not None
        and repair(context, draft, item)
        for item in errors
    )


def _left(draft: Draft, errors: list[Problem]) -> None:
    """Registra os erros que ficaram para a pessoa."""
    for number, item in enumerate(errors):
        draft.add(
            Pending(
                "check",
                f"{item.code}: {item.message}",
                item.path,
                options=(Option("edit", "change the project", None),),
                subject=str(number),
            )
        )


def settle(context: Context, draft: Draft, check: Check) -> None:
    """Confere a plataforma nova e cede o que for preciso.

    Parameters
    ----------
    context : Context
        As placas.
    draft : Draft
        O documento em montagem.
    check : Callable of str
        Confere o texto de uma plataforma e dá os achados.
    """
    errors: list[Problem] = []
    for _ in range(_ROUNDS):
        found = check(draft.render(context.target))
        errors = [item for item in found if item.severity == "error"]
        if not _round(context, draft, errors):
            break
    _left(draft, errors)
