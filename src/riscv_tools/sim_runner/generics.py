"""Which generics the toplevel of a simulation declares.

A platform can switch a generic off (`INSTR_FILE: false`) when its
toplevel has no such generic, for example a top whose memória de
instruções sits in the SDRAM chip and so has no `instr_file`. GHDL
refuses `-gROM_FILE=False` for a generic the entity does not have, so
the runner leaves out a parameter that is off and that the toplevel does
not declare. An enabled parameter is always passed, and an undeclared
one then fails in GHDL with its own message.

A PLIC line (`riscv_tools.memory_map.irq_lines`) is left out unless the
toplevel declares its generic: an older top has the line fixed.
"""

from collections.abc import Mapping
from typing import Any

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


def to_declared(
    parameters: Mapping[str, Any], declared: set[str] | None
) -> dict[str, Any]:
    """Leave out the PLIC lines that the top does not declare.

    Parameters
    ----------
    parameters : mapping of {str: Any}
        The `sim.parameters`.
    declared : set of str or None
        The generics of the toplevel, in lower case; None keeps every
        parameter as written, except the PLIC lines.

    Returns
    -------
    dict of {str: Any}
        The parameters that go to the simulator.
    """
    known = declared or set[str]()
    return {
        name: value
        for name, value in parameters.items()
        if name.lower() not in IRQ_GENERICS or name.lower() in known
    }


def merged_to_declared(
    defaults: Mapping[str, Any],
    own: Mapping[str, Any],
    declared: set[str] | None,
) -> dict[str, Any]:
    """Join two sets of parameters.

    Parameters
    ----------
    defaults : mapping of {str: Any}
        The parameters of the `sim` section.
    own : mapping of {str: Any}
        The ones that win over them, such as `act.sim_parameters`.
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
