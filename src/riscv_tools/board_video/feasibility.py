"""Se a placa roda um vídeo resolvido, pelo PLL e pela memória."""

from fractions import Fraction
from typing import Any

from riscv_tools.board_clocks import ClockRole
from riscv_tools.board_video.plan import PALETTE_ENTRIES, VideoPlan
from riscv_tools.pll_generator import PllError, solve

VIDEO_ROLE = "video"
# Bits do endereço de palavra da janela da entidade `video`.
WINDOW_BITS = 16


def pixel_clock_problem(
    plan: VideoPlan,
    reference_mhz: Fraction,
    others: tuple[ClockRole, ...],
    pll: dict[str, Any],
) -> str | None:
    """Diz se o PLL consegue fazer o relógio de pixel.

    O relógio de pixel é mais uma saída do PLL que já faz os relógios da
    plataforma, então precisa dividir o oscilador deles.

    Parameters
    ----------
    plan : VideoPlan
        O vídeo resolvido.
    reference_mhz : Fraction
        A frequência que alimenta o PLL.
    others : tuple of ClockRole
        Os relógios que a plataforma já pede ao PLL.
    pll : dict of str to Any
        A seção `pll` da família.

    Returns
    -------
    str or None
        A mensagem, ou None quando o PLL faz todos os relógios.
    """
    clock = ClockRole(VIDEO_ROLE, Fraction(str(plan.mode.pixel_clock_mhz)), 0)
    try:
        solve(reference_mhz, (*others, clock), pll)
    except PllError as bad:
        alone = _alone(clock, reference_mhz, pll)
        return (
            f"pixel clock {plan.mode.pixel_clock_mhz} MHz of mode "
            f"{plan.mode.name} cannot be made by the PLL"
            f"{alone}: {str(bad).removeprefix('E ')}"
        )
    return None


def _alone(
    clock: ClockRole, reference_mhz: Fraction, pll: dict[str, Any]
) -> str:
    """Diz se o PLL alcança o relógio de pixel sozinho.

    Parameters
    ----------
    clock : ClockRole
        O relógio de pixel.
    reference_mhz : Fraction
        A frequência que alimenta o PLL.
    pll : dict of str to Any
        A seção `pll` da família.

    Returns
    -------
    str
        Uma frase que separa a causa, o próprio relógio ou os outros
        relógios da plataforma.
    """
    try:
        solve(reference_mhz, (clock,), pll)
    except PllError:
        return " from this reference"
    return " together with the other clocks of the platform"


def framebuffer_problem(
    plan: VideoPlan, free_blocks: int, total_blocks: int, block_bits: int
) -> str | None:
    """Diz se o framebuffer cabe nos blocos de memória livres.

    Parameters
    ----------
    plan : VideoPlan
        O vídeo resolvido.
    free_blocks : int
        Os blocos de memória que o resto da plataforma deixa livres.
    total_blocks : int
        Os blocos de memória do dispositivo.
    block_bits : int
        Os bits de um bloco de memória.

    Returns
    -------
    str or None
        A mensagem, ou None quando o framebuffer cabe.
    """
    needed = -(-plan.memory_bits // block_bits)
    if needed <= free_blocks:
        return None
    palette = (
        f" plus a palette of {PALETTE_ENTRIES} entries" if plan.indexed else ""
    )
    return (
        f"framebuffer {plan.fb_width}x{plan.fb_height} at "
        f"{plan.pixel_bits} bits per pixel{palette} needs {needed} memory "
        f"blocks but only {max(free_blocks, 0)} of {total_blocks} are free; "
        f"write io.video fb_width and fb_height smaller or a lower "
        f"channel_bits"
    )


def window_problem(plan: VideoPlan) -> str | None:
    """Diz se o framebuffer cabe na janela do periférico.

    O framebuffer ocupa a metade superior da janela de `WINDOW_BITS` bits
    de endereço da entidade `video`.

    Parameters
    ----------
    plan : VideoPlan
        O vídeo resolvido.

    Returns
    -------
    str or None
        A mensagem, ou None quando o framebuffer cabe.
    """
    room = 1 << (WINDOW_BITS - 1)
    if plan.framebuffer_words <= room:
        return None
    return (
        f"framebuffer {plan.fb_width}x{plan.fb_height} at "
        f"{plan.pixel_bits} bits per pixel takes {plan.framebuffer_words} "
        f"words but the window of the video peripheral holds {room}; "
        f"write io.video fb_width and fb_height smaller"
    )
