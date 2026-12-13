"""The names of the switches, the current ones and the clearer new ones.

The constants and the generics that turn a feature on are changing from
the `HAS_` and `IS_` prefixes to prefixes that say what they switch
(`ISA_`, `PRIV_`, `MEM_`, `CAP_`, `SOC_`, `DBG_`, `OPT_`). While the RTL
moves repository by repository, every input takes either spelling, and
inside the Tools a name is always the current one.

This is the only table of the two spellings. A switch that is going
away (`HAS_MULTIPLICATION`, `HAS_SSCOF`) has no new name.
"""

from collections.abc import Mapping
from typing import Any, cast

# Constants of the `config_pkg` and of the package of the map.
CONSTANTS: dict[str, str] = {
    "IS_64": "RV64",
    "IS_E": "RVE",
    "HAS_M": "ISA_M",
    "HAS_ZMMUL": "ISA_ZMMUL",
    "HAS_ZICSR": "ISA_ZICSR",
    "HAS_ZICNTR": "ISA_ZICNTR",
    "HAS_ZIHPM": "ISA_ZIHPM",
    "HAS_SSCOFPMF": "ISA_SSCOFPMF",
    "HAS_ZIFENCEI": "ISA_ZIFENCEI",
    "HAS_ZICCLSM": "ISA_ZICCLSM",
    "HAS_ZICOND": "ISA_ZICOND",
    "HAS_ZIMOP": "ISA_ZIMOP",
    "HAS_ZIHINTNTL": "ISA_ZIHINTNTL",
    "HAS_ZIHINTPAUSE": "ISA_ZIHINTPAUSE",
    "HAS_INTERRUPTS": "PRIV_M_INTERRUPTS",
    "HAS_ACCESS_FAULTS": "PRIV_ACCESS_FAULTS",
    "HAS_ICACHE": "MEM_L1I",
    "HAS_DCACHE": "MEM_L1D",
    "HAS_ANY_COUNTER": "CAP_COUNTERS",
}

# Generics of the entities and keys of the matrix of profiles.
GENERICS: dict[str, str] = {
    "has_trace": "dbg_trace",
    "has_e": "rve",
    "has_m": "isa_m",
    "has_zmmul": "isa_zmmul",
    "has_zicsr": "isa_zicsr",
    "has_zicntr": "isa_zicntr",
    "has_zihpm": "isa_zihpm",
    "has_sscofpmf": "isa_sscofpmf",
    "has_zifencei": "isa_zifencei",
    "has_zicclsm": "isa_zicclsm",
    "has_zicond": "isa_zicond",
    "has_zimop": "isa_zimop",
    "has_zihintntl": "isa_zihintntl",
    "has_zihintpause": "isa_zihintpause",
    "has_interrupts": "priv_m_interrupts",
    "has_access_faults": "priv_access_faults",
    "has_icache": "mem_l1i",
    "has_dcache": "mem_l1d",
    "has_dcache_bypass": "mem_l1d_bypass",
    "has_uart": "soc_uart",
    "has_uart_jtag": "soc_uart_jtag",
    "has_uart_pins": "soc_uart_pins",
    "has_timer": "soc_timer",
    "has_switches": "soc_switches",
    "has_keys": "soc_keys",
    "has_display": "soc_display",
    "has_flash_ctrl": "soc_flash_ctrl",
    "has_flash_controller": "soc_flash_ctrl",
    "has_peripherals": "soc_peripherals",
    "has_dp": "opt_dp",
    "has_rw": "opt_rw",
    "has_tone": "opt_tone",
    "has_flow_control": "opt_flow_control",
}

# The fields of an entry of `peripherals` that are one of the generics.
PERIPHERAL_FIELDS: dict[str, str] = {
    name: GENERICS[name]
    for name in ("has_dp", "has_rw", "has_tone", "has_flow_control")
}


def current_name(name: str, table: Mapping[str, str]) -> str:
    """Give the current spelling of a name written either way.

    Parameters
    ----------
    name : str
        A current name, a new one or neither.
    table : mapping of {str: str}
        `CONSTANTS`, `GENERICS` or `PERIPHERAL_FIELDS`.

    Returns
    -------
    str
        The current name of which `name` is the new one, else `name`.
    """
    return next((old for old, new in table.items() if new == name), name)


def with_current_keys(
    mapping: Mapping[str, Any], table: Mapping[str, str], where: str
) -> dict[str, Any]:
    """Rewrite the keys of a mapping to the current spelling.

    Parameters
    ----------
    mapping : mapping of {str: Any}
        What was written, with either spelling.
    table : mapping of {str: str}
        `CONSTANTS`, `GENERICS` or `PERIPHERAL_FIELDS`.
    where : str
        What was written, for the message.

    Returns
    -------
    dict of {str: Any}
        The same values under the current names, in the order written.

    Raises
    ------
    ValueError
        If the two spellings of a name are written with different
        values.
    """
    found: dict[str, Any] = {}
    written: dict[str, str] = {}
    for key, value in mapping.items():
        name = current_name(key, table)
        if name in found and found[name] != value:
            raise ValueError(
                f"{where}: {written[name]} and {key} are the same switch "
                "and have different values"
            )
        found[name] = value
        written[name] = key
    return found


def spelled(block: Mapping[str, Any], name: str) -> str:
    """Give the spelling a block of a platform uses for a field.

    Parameters
    ----------
    block : mapping of {str: Any}
        An entry of `peripherals`, as written.
    name : str
        The current name of the field.

    Returns
    -------
    str
        The new spelling when the block writes it, else `name`.
    """
    new = PERIPHERAL_FIELDS.get(name, name)
    return new if new in block else name


def current_peripherals(block: Mapping[str, Any]) -> dict[str, Any]:
    """Give the fields of every peripheral their current names.

    Parameters
    ----------
    block : mapping of {str: Any}
        The `peripherals` of a platform, by name.

    Returns
    -------
    dict of {str: Any}
        A copy with each field under its current name.

    Raises
    ------
    ValueError
        If the two names of a field have different values.
    """
    return {
        name: with_current_keys(
            cast("dict[str, Any]", entry),
            PERIPHERAL_FIELDS,
            f"peripheral {name}",
        )
        if isinstance(entry, dict)
        else entry
        for name, entry in block.items()
    }
