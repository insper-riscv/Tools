"""A regra da memória em lógica (`storage: lut`): V29.

O cabimento dela é do estimador (V11 e V12). Aqui ficam os avisos do
que a lógica não alcança: o que a placa sem MLAB perde e o que a JTAG
não regrava.
"""

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import Finding, warning
from riscv_tools.memory_map.storage import DATA, LOADED, lut_memories


def rule_v29(ctx: Context) -> list[Finding]:
    """Avisa o que a memória em lógica pede da placa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        O aviso da primeira memória de instruções numa FPGA sem MLAB,
        que são duas ROMs com o conteúdo só do bitstream, e o da
        memória de dados que a JTAG não alcança.
    """
    uses = {item.use for item in lut_memories(ctx.platform)}
    found: list[Finding] = []
    if LOADED in uses and ctx.board.resources.logic.kind != "alm":
        found.append(
            warning(
                "V29",
                "memory.instructions storage lut in the first memory on "
                f"board '{ctx.board.board}' has no MLAB: it is two ROMs "
                "with the content of the bitstream, and the JTAG loader "
                "does not rewrite it; generate the bitstream again to "
                "change the program",
            )
        )
    if DATA in uses:
        found.append(
            warning(
                "V29",
                "memory.data storage lut cannot be reached through JTAG: "
                "tests, tohost, ram load, dump and zero need storage: block",
            )
        )
    return found
