"""Que generics o toplevel de uma simulação declara.

Uma plataforma pode desligar um generic (`INSTR_FILE: false`) quando o
toplevel dela não o tem, por exemplo um topo cuja memória de instruções
fica no chip de SDRAM e que por isso não tem `instr_file`. O GHDL recusa
`-gROM_FILE=False` para um generic que a entidade não tem, então o
runner deixa de fora um parâmetro que está desligado e que o toplevel
não declara. Um parâmetro ligado é sempre passado, e um não declarado
falha no GHDL com a mensagem dele.

Uma linha do PLIC (`riscv_tools.interrupt_map.irq_lines`) fica de
fora, a menos que o toplevel declare o generic dela, porque um topo
mais antigo tem a linha fixa.
"""

from collections.abc import Mapping
from typing import Any

from riscv_tools.interrupt_map.irq_lines import IRQ_GENERICS
from riscv_tools.rtl_names import declared_generics

__all__ = [
    "declared_generics",
    "merged_to_declared",
    "to_declared",
    "without_undeclared_off",
]

_OFF = ("false", "off")


def _is_off(value: Any) -> bool:
    """Diz se o valor de um parâmetro desliga o generic."""
    return value is False or str(value).strip().lower() in _OFF


def without_undeclared_off(
    parameters: Mapping[str, Any], declared: set[str] | None
) -> dict[str, Any]:
    """Tira os parâmetros que estão desligados e faltam no toplevel.

    Parameters
    ----------
    parameters : mapping of {str: Any}
        Os `sim.parameters`, com os modelos preenchidos.
    declared : set of str or None
        Os generics do toplevel (`declared_generics`); None mantém todos
        os parâmetros.

    Returns
    -------
    dict of {str: Any}
        Os parâmetros a passar ao GHDL.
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
    """Deixa de fora as linhas do PLIC que o topo não declara.

    Parameters
    ----------
    parameters : mapping of {str: Any}
        Os `sim.parameters`.
    declared : set of str or None
        Os generics do toplevel, em minúsculas; None mantém todos os
        parâmetros como escritos, menos as linhas do PLIC.

    Returns
    -------
    dict of {str: Any}
        Os parâmetros que vão ao simulador.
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
    """Junta dois conjuntos de parâmetros.

    Parameters
    ----------
    defaults : mapping of {str: Any}
        Os parâmetros da seção `sim`.
    own : mapping of {str: Any}
        Os que vencem sobre eles, como `act.sim_parameters`.
    declared : set of str or None
        Os generics do toplevel (`to_declared`).

    Returns
    -------
    dict of {str: Any}
        Os dois, cada chave uma vez.
    """
    winners = to_declared(own, declared)
    taken = {name.lower() for name in winners}
    kept = {
        name: value
        for name, value in to_declared(defaults, declared).items()
        if name.lower() not in taken
    }
    return kept | winners
