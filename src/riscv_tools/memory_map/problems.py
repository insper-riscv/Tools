"""Reúne os problemas de coerência das seções de uma plataforma."""

from typing import Any

from riscv_tools.core_map import core_checks
from riscv_tools.interrupt_map import interrupts
from riscv_tools.memory_choice import banks, chip_split
from riscv_tools.memory_map.core import Mismatch
from riscv_tools.memory_map.validation import validate_platform
from riscv_tools.sdram_clock import sdram_clock


def platform_problems(
    platform: dict[str, Any],
    generics: dict[str, bool | int] | None = None,
    xlen: int | None = None,
) -> list[Mismatch]:
    """Confere mapa, bancos, chips, interrupções e clocks.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    generics : dict of {str: bool or int}, optional
        Os generics do perfil; sem eles, as checagens que precisam do
        perfil (as interrupções, a V-A5) são puladas.
    xlen : int, optional
        A largura de registrador da V-A2 e da V-A5, no lugar da do
        perfil da plataforma.

    Returns
    -------
    list of Mismatch
        Os problemas; vazio quando a plataforma é coerente.
    """
    return (
        validate_platform(platform, generics, xlen)
        + core_checks.problems(platform, xlen)
        + banks.problems(platform)
        + chip_split.problems(platform)
        + interrupts.problems(platform, generics)
        + sdram_clock.problems(platform)
    )
