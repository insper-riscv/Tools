"""Diz se uma plataforma precisa dos generics do seu perfil.

O `generate-memory-map` e o `check-memory-map` respondem a pergunta do
mesmo jeito, para que uma plataforma que um recusa o outro também recuse.
"""

from typing import Any

from riscv_tools.memory_map import interrupts
from riscv_tools.memory_map import memory as memory_choice
from riscv_tools.memory_map.core import address_bits
from riscv_tools.memory_map.profile import xlen_of


def needs_profile(platform: dict[str, Any], wanted: dict[str, Any]) -> bool:
    """Diz se as checagens e os arquivos precisam dos generics do perfil.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    wanted : dict of {str: Any}
        A seção `generate`.

    Returns
    -------
    bool
        True com uma seção `memory` ou `interrupts`, com um `config_pkg`
        a escrever, ou quando `address_bits` é menor que a largura do
        registrador (a V-A5 precisa das falhas de acesso do perfil).
    """
    if (
        memory_choice.declared(platform)
        or interrupts.declared(platform)
        or "config_pkg" in wanted
    ):
        return True
    try:
        return address_bits(platform) < xlen_of(platform)
    except ValueError:
        return False
