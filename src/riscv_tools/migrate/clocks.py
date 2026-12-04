"""As regras dos relógios e do console."""

from typing import Any, cast

from riscv_tools.migrate.context import CHIP_OF, Context
from riscv_tools.migrate.draft import Draft
from riscv_tools.migrate.memories import used_types
from riscv_tools.migrate.pending import Option, Pending, keep, setting

_CORE = ("core", "fetch")
_PINS = "pinos"
_BOARD_TUNED = ("cas_latency", "pin_phase_ps")


def _clock(draft: Draft, name: str) -> dict[str, Any]:
    """Lê um relógio do documento, vazio quando não há."""
    found: Any = draft.value("clocks", name)
    return cast("dict[str, Any]", found) if isinstance(found, dict) else {}


def _custom(context: Context, draft: Draft) -> dict[str, dict[str, Any]]:
    """Lista os relógios do núcleo mais rápidos que o padrão."""
    defaults = context.target.clocks
    return {
        name: clock
        for name in _CORE
        if (clock := _clock(draft, name))
        and name in defaults
        and float(clock.get("mhz", 0)) > defaults[name].mhz
    }


def _default_clock(context: Context, name: str) -> dict[str, Any]:
    """Escreve o relógio padrão de um papel."""
    clock = context.target.clocks[name]
    phase = {} if clock.phase_ps is None else {"phase_ps": clock.phase_ps}
    return {"mhz": clock.mhz, **phase}


def _core_clocks(context: Context, draft: Draft) -> None:
    """Confere os relógios do núcleo contra o medido na placa nova."""
    custom = _custom(context, draft)
    if not custom:
        return
    fastest = max(float(clock["mhz"]) for clock in custom.values())
    fmax = context.family.fmax_by_grade.get(context.board.speed_grade)
    if fmax is None or fastest <= fmax:
        draft.add(
            Pending(
                "clock_check",
                f"the core clock of {fastest:g} MHz was kept; check the "
                f"timing on board {context.board.board}",
                ("clocks", "core"),
                "warning",
                (keep(f"keep {fastest:g} MHz"),),
            )
        )
        return
    back = tuple(setting(("clocks", n), c) for n, c in custom.items())
    for name in custom:
        draft.set(("clocks", name), _default_clock(context, name))
    default = context.target.clocks["core"].mhz
    draft.add(
        Pending(
            "clock",
            f"the core clock of {fastest:g} MHz is above the measured "
            f"maximum of board {context.board.board} (about {fmax:g} MHz); "
            f"the new project uses {default:g} MHz",
            ("clocks", "core"),
            options=(
                keep(f"keep {default:g} MHz"),
                Option("original", f"use {fastest:g} MHz", back),
            ),
        )
    )


def _limit(context: Context, draft: Draft) -> float | None:
    """Dá o relógio máximo dos chips de memória em uso."""
    limits: list[float] = []
    for kind in sorted(used_types(draft) & set(CHIP_OF)):
        name = context.chip_name(context.board, kind)
        chip = context.catalog.load_chip(name) if name else None
        if chip is not None and chip.max_mhz is not None:
            limits.append(chip.max_mhz)
    return min(limits, default=None)


def _tuning(context: Context, draft: Draft) -> None:
    """Tira o ajuste do relógio de memória feito para outro chip."""
    same = context.chip_name(context.source, "sdram") == context.chip_name(
        context.board, "sdram"
    )
    present = [k for k in _BOARD_TUNED if k in _clock(draft, "mem")]
    if same or not present:
        return
    for key in present:
        draft.delete("clocks", "mem", key)
    draft.add(
        Pending(
            "clock_tuning",
            f"{', '.join(present)} of clocks.mem was tuned for the memory "
            f"chip of board {context.source.board} and was not carried",
            ("clocks", "mem"),
            "warning",
            (keep("use the default of the board"),),
        )
    )


def _mem_clock(context: Context, draft: Draft) -> None:
    """Dá o relógio das memórias fora da FPGA, ou o tira."""
    default = context.target.clocks.get("mem")
    if not used_types(draft) & set(CHIP_OF):
        draft.delete("clocks", "mem")
        return
    if default is None:
        return
    if not _clock(draft, "mem"):
        draft.set(("clocks", "mem"), {"mhz": default.mhz})
        return
    _tuning(context, draft)
    mhz = float(_clock(draft, "mem").get("mhz", 0))
    limit = _limit(context, draft)
    if limit is None or mhz <= limit:
        return
    chosen = min(default.mhz, limit)
    draft.set(("clocks", "mem", "mhz"), chosen)
    draft.add(
        Pending(
            "clock_mem",
            f"the memory clock of {mhz:g} MHz is above the limit of the "
            f"chip of board {context.board.board} ({limit:g} MHz); the new "
            f"project uses {chosen:g} MHz",
            ("clocks", "mem", "mhz"),
            options=(keep(f"keep {chosen:g} MHz"),),
        )
    )


def _console(context: Context, draft: Draft) -> None:
    """Troca o console em pinos por JTAG numa placa sem UART."""
    if draft.value("console") != _PINS or context.board.console.uart:
        return
    draft.set(("console",), context.target.console)
    draft.add(
        Pending(
            "console",
            f"the console was on pins and board {context.board.board} has "
            f"no UART; the new project uses {context.target.console}",
            ("console",),
            options=(keep(f"keep the console {context.target.console}"),),
        )
    )


def adapt(context: Context, draft: Draft) -> None:
    """Leva os relógios e o console para a placa nova.

    Parameters
    ----------
    context : Context
        As placas.
    draft : Draft
        O documento, já com as memórias da placa nova.
    """
    _core_clocks(context, draft)
    _mem_clock(context, draft)
    _console(context, draft)
