"""Os parâmetros `DBG_TRACE*` da tabela e as regras entre eles.

A leitura da plataforma e os comandos de trace conferem o mesmo
conjunto, sem gerar o `config_pkg`.
"""

from collections.abc import Mapping

from riscv_tools.extensions.parameters import check_values
from riscv_tools.extensions.table import TABLE

TRACE_PREFIX = "DBG_TRACE"
TRACE_PARAMETERS = tuple(
    p for p in TABLE.parameters if p.name.startswith(TRACE_PREFIX)
)
_RULES = tuple(
    r
    for r in TABLE.parameter_rules
    if all(c.name.startswith(TRACE_PREFIX) for c in (*r.when, *r.needs))
)


def trace_problem(chosen: Mapping[str, str], target: str = "") -> str:
    """Confere os `DBG_TRACE*` como o `check_config` faria.

    Parameters
    ----------
    chosen : mapping of {str: str}
        Os valores escritos; os demais ficam no padrão.
    target : str, optional
        O `target` da plataforma.

    Returns
    -------
    str
        A mensagem do primeiro valor ou regra recusado; vazia se nenhum.
    """
    return check_values(TRACE_PARAMETERS, _RULES, chosen, target)
