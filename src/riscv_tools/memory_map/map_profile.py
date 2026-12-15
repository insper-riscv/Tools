"""The constants of the profile in the package of the map.

The package of the map carries `RVE` and one `HAS_*` constant for each
extension of the core, next to what the peripherals need.
"""

from pathlib import Path
from typing import Any

from riscv_tools.extensions import TABLE
from riscv_tools.memory_map.profile import SWITCHES, resolve, with_implied

_NAMES = {e.switch: e.name for e in TABLE.extensions}


def profile_lines(platform: dict[str, Any], platform_file: Path) -> str:
    """Write the VHDL constants of the platform profile.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    platform_file : Path
        The platform YAML, which locates the profile specification.

    Returns
    -------
    str
        `RVE` (true for the RV32E) and, when the platform names the
        profile specification, one `HAS_*` switch per extension of the
        core.
    """
    base, generics, _ = resolve(platform, platform_file)
    # O `check-memory-map` compara as `HAS_*` daqui com as do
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
