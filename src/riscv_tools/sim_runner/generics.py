"""Which generics the toplevel of a simulation declares.

A platform can switch a generic off (`ROM_FILE: false`) when its
toplevel has no such generic, for example a top whose FLASH sits in the
SDRAM chip and so has no `rom_file`. GHDL refuses `-gROM_FILE=False` for
a generic the entity does not have, so the runner leaves out a parameter
that is off and that the toplevel does not declare. An enabled parameter
is always passed, and an undeclared one then fails in GHDL with its own
message.

A switch the platform writes with one of its two names
(`riscv_tools.names`) goes to GHDL with the one the toplevel declares.

A PLIC line (`riscv_tools.memory_map.irq_lines`) is left out unless the
toplevel declares its generic: an older top has the line fixed.
"""

from collections.abc import Mapping
from typing import Any

from riscv_tools import memory_names, names
from riscv_tools.memory_map.irq_lines import IRQ_GENERICS
from riscv_tools.rtl_names import declared_generics

__all__ = [
    "declared_generics",
    "merged_to_declared",
    "to_declared",
    "without_undeclared_off",
]

_OFF = ("false", "off")


def _is_off(value: Any) -> bool:
    """Tell whether a parameter value switches the generic off."""
    return value is False or str(value).strip().lower() in _OFF


def without_undeclared_off(
    parameters: Mapping[str, Any], declared: set[str] | None
) -> dict[str, Any]:
    """Drop the parameters that are off and the toplevel lacks.

    Parameters
    ----------
    parameters : mapping of {str: Any}
        The `sim.parameters`, with their templates filled.
    declared : set of str or None
        The generics of the toplevel (`declared_generics`); None keeps
        every parameter.

    Returns
    -------
    dict of {str: Any}
        The parameters to pass to GHDL.
    """
    if declared is None:
        return dict(parameters)
    return {
        name: value
        for name, value in parameters.items()
        if name.lower() in declared or not _is_off(value)
    }


_GENERICS = names.GENERICS | memory_names.GENERICS


def _other_spellings(name: str) -> list[str]:
    """List the other names of a generic, in lower case."""
    low = name.lower()
    new = _GENERICS.get(names.current_name(low, _GENERICS))
    if new is None:
        return []
    spellings = [new, *(k for k, v in _GENERICS.items() if v == new)]
    return [spelling for spelling in spellings if spelling != low]


def to_declared(
    parameters: Mapping[str, Any], declared: set[str] | None
) -> dict[str, Any]:
    """Give the parameters of a simulation the names the top declares.

    Parameters
    ----------
    parameters : mapping of {str: Any}
        The `sim.parameters`, with either spelling of each switch.
    declared : set of str or None
        The generics of the toplevel, in lower case; None keeps every
        parameter as written, except the PLIC lines.

    Returns
    -------
    dict of {str: Any}
        The parameters, each switch under its name in the toplevel.

    Raises
    ------
    ValueError
        If two names of one switch have different values.
    """
    known = declared or set[str]()
    parameters = {
        name: value
        for name, value in parameters.items()
        if name.lower() not in IRQ_GENERICS or name.lower() in known
    }
    if declared is None:
        return parameters
    found: dict[str, Any] = {}
    for name, value in parameters.items():
        target = name
        if name.lower() not in declared:
            target = next(
                (s for s in _other_spellings(name) if s in declared), name
            )
        previous = next(
            (key for key in found if key.lower() == target.lower()), None
        )
        if previous is None:
            found[target] = value
        elif str(found[previous]).lower() != str(value).lower():
            raise ValueError(
                f"sim.parameters: two names of {target.lower()} have "
                "different values"
            )
    return found


def merged_to_declared(
    defaults: Mapping[str, Any],
    own: Mapping[str, Any],
    declared: set[str] | None,
) -> dict[str, Any]:
    """Join two sets of parameters under the names the top declares.

    Parameters
    ----------
    defaults : mapping of {str: Any}
        The parameters of the `sim` section.
    own : mapping of {str: Any}
        The ones that win over them, such as `act.sim_parameters`,
        even when they write a switch with its other name.
    declared : set of str or None
        The generics of the toplevel (`to_declared`).

    Returns
    -------
    dict of {str: Any}
        Both, each switch once.
    """
    winners = to_declared(own, declared)
    taken = {name.lower() for name in winners}
    kept = {
        name: value
        for name, value in to_declared(defaults, declared).items()
        if name.lower() not in taken
    }
    return kept | winners
