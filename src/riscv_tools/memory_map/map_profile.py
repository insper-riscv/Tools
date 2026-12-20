"""As constantes do perfil no pacote do mapa.

O pacote do mapa leva `RVE` e uma constante para cada extensão do core
(`ISA_*` e `PRIV_*`), ao lado do que os periféricos precisam.
"""

from pathlib import Path
from typing import Any

from riscv_tools.extensions import TABLE
from riscv_tools.memory_map.profile import SWITCHES, resolve, with_implied

_NAMES = {e.switch: e.name for e in TABLE.extensions}


def profile_lines(platform: dict[str, Any], platform_file: Path) -> str:
    """Escreve as constantes VHDL do perfil da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    platform_file : Path
        O YAML da plataforma, que localiza a especificação de perfil.

    Returns
    -------
    str
        `RVE` (verdadeiro no RV32E) e, quando a plataforma nomeia a
        especificação de perfil, uma constante por extensão do core
        (`ISA_*` e `PRIV_*`).
    """
    base, generics, _ = resolve(platform, platform_file)
    # O `check-memory-map` compara estas constantes com as do
    # `config_pkg`, então os dois ligam as mesmas.
    generics = with_implied(generics)
    lines = (
        "\t-- O perfil é o RV32E (16 registradores); falso é o RV32I (32).\n"
        f"\tconstant RVE                : boolean  := "
        f"{str(base == 'e').lower()};\n"
    )
    for key in SWITCHES:
        if key in generics:
            lines += (
                f"\t-- A extensão {_NAMES[key]} está no perfil.\n"
                f"\tconstant {key.upper():<19} : boolean  := "
                f"{str(bool(generics[key])).lower()};\n"
            )
    return lines
