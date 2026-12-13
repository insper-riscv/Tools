"""The constants of the profile in the package of the map.

The package of the map carries `IS_E` and one `HAS_*` constant for each
extension of the core, next to what the peripherals need. When the
project already declares the new names (`riscv_tools.rtl_names`), the
package declares them too, as aliases.
"""

from pathlib import Path
from typing import Any

from riscv_tools.memory_map.profile import SWITCHES, resolve, with_implied
from riscv_tools.rtl_names import alias_lines, declares_new_names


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
        `IS_E` (true for the RV32E) and, when the platform names the
        profile specification, one `HAS_*` switch per extension of the
        core.
    """
    base, generics, _ = resolve(platform, platform_file)
    # O `check-memory-map` compara as `HAS_*` daqui com as do
    # `config_pkg`, então os dois ligam as mesmas.
    generics = with_implied(generics)
    lines = (
        "\t-- O perfil é o RV32E (16 registradores); falso é o RV32I (32).\n"
        f"\tconstant IS_E                : boolean  := "
        f"{str(base == 'e').lower()};\n"
    )
    for key in SWITCHES:
        if key in generics:
            lines += (
                f"\t-- A extensão {key[4:].capitalize()} está no perfil.\n"
                f"\tconstant {key.upper():<19} : boolean  := "
                f"{str(bool(generics[key])).lower()};\n"
            )
    return lines


def with_new_names(package: str, name: str, platform_file: Path) -> str:
    """Add the new names of the constants to the package of the map.

    Parameters
    ----------
    package : str
        The rendered package.
    name : str
        Its name.
    platform_file : Path
        The platform YAML, from where the project is looked for.

    Returns
    -------
    str
        The package, with the aliases at the end of its declarations
        when the project declares the new names.
    """
    if not declares_new_names(platform_file.parent):
        return package
    end = f"\nend package {name};"
    return package.replace(end, f"\n{alias_lines(package)}\n{end}")
