"""As regras da saída de vídeo, V20, V21 e V22."""

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import Finding, error, warning
from riscv_tools.board_check.rules_fit import capacity_of, estimate_context
from riscv_tools.board_clocks import clock_plan
from riscv_tools.board_inputs import (
    BoardInputs,
    InputError,
    board_view,
    chip_view,
    family_view,
)
from riscv_tools.board_video import (
    VideoError,
    VideoPlan,
    framebuffer_problem,
    pixel_clock_problem,
    plan_video,
    window_problem,
)


def _pixel_clock(ctx: Context, plan: VideoPlan) -> list[Finding]:
    """Confere se o PLL da placa faz o relógio de pixel.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.
    plan : VideoPlan
        O vídeo resolvido.

    Returns
    -------
    list of Finding
        O erro V21. Vazio quando o PLL o faz, ou quando os relógios da
        plataforma são inválidos (as regras de relógio dizem isso).
    """
    inputs = BoardInputs(
        ctx.platform,
        board_view(ctx.board),
        {},
        family_view(ctx.family),
        {name: chip_view(chip) for name, chip in ctx.chips.items()},
    )
    try:
        clocks = clock_plan(inputs)
    except InputError:
        return []
    problem = pixel_clock_problem(
        plan,
        clocks.reference_mhz,
        clocks.roles,
        family_view(ctx.family)["pll"],
    )
    return [] if problem is None else [error("V21", problem)]


def _framebuffer(ctx: Context, plan: VideoPlan) -> list[Finding]:
    """Confere se o framebuffer cabe nos blocos de memória livres.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.
    plan : VideoPlan
        O vídeo resolvido.

    Returns
    -------
    list of Finding
        O erro V22. Vazio quando cabe ou quando a placa não tem a
        capacidade para comparar.
    """
    result = estimate_context(ctx)
    if result is not None:
        outcome, capacity = result
        used = outcome.blocks
    else:
        # Sem tabela de calibração só se sabe o total do dispositivo.
        found = capacity_of(ctx.board)
        if found is None:
            return []
        capacity, used = found, 0
    problem = framebuffer_problem(
        plan,
        capacity.ram_blocks - used,
        capacity.ram_blocks,
        capacity.bits_per_block,
    )
    return [] if problem is None else [error("V22", problem)]


def rule_video(ctx: Context) -> list[Finding]:
    """Confere contra a placa o vídeo que a plataforma pede.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa e o catálogo de modos.

    Returns
    -------
    list of Finding
        V20 para um modo que não existe, uma proporção que não casa com
        o tamanho, um modo fora do manual ou mais bits do que a placa
        liga; V21 para um relógio de pixel que o PLL não faz; V22 para um
        framebuffer que não cabe. Vazio quando a plataforma não pede
        vídeo.
    """
    request = ctx.fields.video
    if request is None:
        return []
    role = ctx.board.video
    if role is None:
        return [
            error(
                "V20",
                f"io.video asked but board '{ctx.board.board}' has no "
                f"io.video",
            )
        ]
    try:
        plan = plan_video(role, ctx.video_modes, request)
    except VideoError as bad:
        return [error("V20", str(bad))]
    found = [warning("V20", text[2:]) for text in plan.warnings]
    window = window_problem(plan)
    if window is not None:
        found.append(error("V22", window))
    return found + _pixel_clock(ctx, plan) + _framebuffer(ctx, plan)
