"""Acha os papéis que os blocos de grupos usam e o `io` não lista."""

from typing import Any

from riscv_tools.memory_map.board_gpio import block_roles, io_block_list


def missing_block_roles(
    platform: dict[str, Any], present: set[str]
) -> dict[str, str]:
    """Lista os papéis dos blocos que ainda não têm portas.

    Um bloco `gpio` ou `seg_display` traz os pinos do papel mesmo sem
    ele estar no `io` da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma.
    present : set of str
        Os papéis que já têm portas.

    Returns
    -------
    dict of {str: str}
        Cada papel que falta e o bloco que o pede, na ordem dos blocos.
    """
    found: dict[str, str] = {}
    for item in io_block_list(platform):
        for role in block_roles(item):
            if role not in present:
                found.setdefault(role, str(item["name"]))
    return found
