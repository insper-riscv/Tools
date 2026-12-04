"""A regra da memória emulada em lógica (`storage: lut`): V26.

O cabimento dela é do estimador (V11 e V12). Aqui ficam as combinações
que a lógica não atende.
"""

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import Finding, error, warning
from riscv_tools.memory_map.storage import LOADED, RAM, lut_memories


def rule_v26(ctx: Context) -> list[Finding]:
    """Confere o que a memória em lógica pede da placa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        O erro da primeira memória de instruções numa FPGA sem MLAB e o
        aviso da memória de dados que a JTAG não alcança.
    """
    uses = {item.use for item in lut_memories(ctx.platform)}
    found: list[Finding] = []
    if LOADED in uses and ctx.board.resources.logic.kind != "alm":
        found.append(
            error(
                "V26",
                "memory.instructions storage lut is not possible in the "
                f"first memory on board '{ctx.board.board}': it is written "
                "through JTAG and starts with the program, and without MLAB "
                "the registers take no initial content; use storage: block",
            )
        )
    if RAM in uses:
        found.append(
            warning(
                "V26",
                "memory.data storage lut cannot be reached through JTAG: "
                "tests, tohost, ram load, dump and zero need storage: block",
            )
        )
    return found
