"""As regras do console e dos papéis de E/S, V4, V5 e V6."""

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import Finding, error, warning
from riscv_tools.board_schema import IoNeed, IoRole, role_count


def rule_v4(ctx: Context) -> list[Finding]:
    """Relata um console em pinos quando a placa não tem UART.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        O erro, quando a plataforma pede o console em pinos.
    """
    if ctx.fields.console != "pins" or ctx.board.console.uart:
        return []
    return [
        error(
            "V4",
            f"console pins needs console.uart but board "
            f"'{ctx.board.board}' declares none; use console jtag",
        )
    ]


def _io_finding(
    role: str, need: IoNeed, have: IoRole | None, board: str
) -> Finding | None:
    """Julga contra a placa um papel que a plataforma pede.

    Parameters
    ----------
    role : str
        O papel.
    need : IoNeed
        O que a plataforma quer.
    have : IoRole or None
        O que a placa tem, None quando não tem o papel.
    board : str
        O nome da placa.

    Returns
    -------
    Finding or None
        A mensagem, ou None quando a placa tem unidades suficientes.
    """
    count = 0 if have is None else role_count(have)
    if count >= need.count:
        return None
    shown = "none" if have is None else str(count)
    if need.need == "required":
        return error(
            "V5",
            f"io.{role} count {need.count} required but board '{board}' "
            f"has {shown}",
        )
    peripheral = role.upper()
    if have is None:
        return warning(
            "V6",
            f"io.{role} optional and not on board '{board}'; "
            f"the {peripheral} peripheral is omitted",
        )
    return warning(
        "V6",
        f"io.{role} count {need.count} optional but board '{board}' has "
        f"{count}; the {peripheral} peripheral is omitted",
    )


def rule_io(ctx: Context) -> list[Finding]:
    """Relata os papéis de E/S que a placa não tem, V5 e V6.

    Um papel obrigatório que a placa não tem, ou tem com menos unidades,
    é erro. Um opcional é aviso, porque o periférico fica de fora e o
    lugar dele fica vazio.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Os erros (V5) e os avisos (V6).
    """
    found = [
        _io_finding(role, need, ctx.board.io.get(role), ctx.board.board)
        for role, need in ctx.fields.io.items()
    ]
    return [finding for finding in found if finding is not None]
