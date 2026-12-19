"""Junta as portas dos papéis que os blocos de grupos usam."""

from collections.abc import Callable
from typing import Any

from riscv_tools.board_inputs import InputError
from riscv_tools.memory_map.board_gpio import block_roles, io_block_list


def block_role_ports[PortT](
    platform: dict[str, Any],
    present: set[str],
    offered: Callable[[str], tuple[list[PortT], int]],
    board: str,
) -> list[PortT]:
    """Monta as portas dos papéis dos blocos que faltam no `io`.

    Um bloco `gpio` ou `seg_display` traz os pinos do papel mesmo sem
    ele estar no `io` da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma.
    present : set of str
        Os papéis que já têm portas.
    offered : callable
        Dá as portas que a placa oferece para um papel e quantos itens
        elas têm.
    board : str
        A placa, para a mensagem.

    Returns
    -------
    list
        As portas dos papéis que faltavam, na ordem dos blocos.

    Raises
    ------
    InputError
        Se a placa não tem o papel de um bloco.
    """
    ports: list[PortT] = []
    seen = set(present)
    for item in io_block_list(platform):
        for role in block_roles(item):
            if role in seen:
                continue
            made, count = offered(role)
            if not count:
                raise InputError(
                    f"peripheral {item['name']}: board {board!r} has no "
                    f"{role} role"
                )
            ports.extend(made)
            seen.add(role)
    return ports
