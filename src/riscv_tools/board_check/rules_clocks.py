"""The rules about the clocks: V7, V8 and V15."""

from fractions import Fraction

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import (
    Finding,
    error,
    mhz_text,
    warning,
)
from riscv_tools.board_clocks.eth import eth_requests
from riscv_tools.board_schema import PlatformVideo
from riscv_tools.board_video import (
    VideoError,
    pixel_request,
    plan_video,
    uses_pixel,
)


def rule_v7(ctx: Context) -> list[Finding]:
    """Report a clock beyond what the PLL or the chip can do.

    Parameters
    ----------
    ctx : Context
        The platform against one board.

    Returns
    -------
    list of Finding
        The errors.
    """
    found: list[Finding] = []
    ceiling = ctx.family.pll.vco_mhz[1]
    for name, clock in ctx.fields.clocks.items():
        if clock.mhz > ceiling:
            found.append(
                error(
                    "V7",
                    f"clocks.{name} {mhz_text(clock.mhz)} MHz exceeds the "
                    f"PLL range of family '{ctx.family.family}' "
                    f"({mhz_text(ceiling)} MHz)",
                )
            )
    mem = ctx.fields.clocks.get("mem")
    for device in dict.fromkeys(
        str(use.device) for use in ctx.used_devices().values()
    ):
        chip = ctx.chip_of(device)
        limit = None if chip is None else chip.max_mhz
        if (
            mem is not None
            and chip is not None
            and limit is not None
            and mem.mhz > limit
        ):
            found.append(
                error(
                    "V7",
                    f"clocks.mem {mhz_text(mem.mhz)} MHz exceeds chip "
                    f"{chip.chip} limit ({mhz_text(limit)} MHz)",
                )
            )
    return found


def rule_v8(ctx: Context) -> list[Finding]:
    """Warn of a core clock above the measured Fmax of the family.

    Parameters
    ----------
    ctx : Context
        The platform against one board.

    Returns
    -------
    list of Finding
        The warning, when there is a measured value to compare with.
    """
    core = ctx.fields.clocks.get("core")
    measured = ctx.family.fmax_by_grade.get(ctx.board.speed_grade)
    if core is None or measured is None or core.mhz <= measured:
        return []
    return [
        warning(
            "V8",
            f"clocks.core {mhz_text(core.mhz)} MHz exceeds the measured "
            f"Fmax (about {mhz_text(measured)} MHz, family "
            f"{ctx.family.family}, grade {ctx.board.speed_grade})",
        )
    ]


def _video_clocks(ctx: Context) -> list[Fraction]:
    """List the clocks the video peripherals ask the PLL for.

    Parameters
    ----------
    ctx : Context
        The platform against one board.

    Returns
    -------
    list of Fraction
        The pixel clock and, when serial, five times it; empty without
        video or with a request the video rules refuse.
    """
    role = ctx.board.video
    request = ctx.fields.video
    if request is None and role is not None and uses_pixel(ctx.platform):
        request = PlatformVideo()
    try:
        plan = (
            None
            if role is None or request is None
            else plan_video(role, ctx.video_modes, request)
        )
        pixel = pixel_request(ctx.platform, plan)
    except VideoError:
        return []
    if pixel is None:
        return []
    return [pixel.mhz, *([5 * pixel.mhz] if pixel.serial else [])]


def pll_outputs(ctx: Context) -> int:
    """Count the PLL outputs the platform needs.

    Each distinct pair of frequency and phase among the clocks is one
    output, an SDRAM adds the output of the clock that leaves for the
    chip, and the RGMII and video peripherals add their own clocks.

    Parameters
    ----------
    ctx : Context
        The platform against one board.

    Returns
    -------
    int
        The outputs.
    """
    outputs = {(c.mhz, c.phase_ps) for c in ctx.fields.clocks.values()}
    mem = ctx.fields.clocks.get("mem")
    sdram = ctx.board.memories.get("sdram")
    uses_sdram = any(
        use.device == "sdram" for use in ctx.used_devices().values()
    )
    if mem is not None and sdram is not None and uses_sdram:
        phase = mem.pin_phase_ps
        if phase is None:
            phase = sdram.clk_phase_ps or 0
        outputs.add((mem.mhz, phase))
    outputs |= {(mhz, ps) for _, mhz, ps in eth_requests(ctx.platform)}
    outputs |= {(mhz, 0) for mhz in _video_clocks(ctx)}
    return len(outputs)


def rule_v15(ctx: Context) -> list[Finding]:
    """Report more clocks than the PLL of the project can make.

    The project has a single PLL, so the outputs of the others do not
    count.

    Parameters
    ----------
    ctx : Context
        The platform against one board.

    Returns
    -------
    list of Finding
        The error, when the clocks pass the outputs of one PLL or the
        board has none.
    """
    provided = ctx.board.resources.plls
    outputs = pll_outputs(ctx)
    limit = ctx.family.pll.outputs_max
    if outputs <= limit and provided != 0:
        return []
    return [
        error(
            "V15",
            f"platform needs {outputs} PLL outputs on one PLL; board "
            f"'{ctx.board.board}' has {limit} on each and provides "
            f"{'?' if provided is None else provided} PLLs",
        )
    ]
