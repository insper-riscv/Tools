"""Lê o status de saída do programa depurado.

O GDB termina com 0 mesmo quando o programa falha. Quem sabe o status é
o OpenOCD, que o recebe pelo *semihosting* e o anota no log dele.
"""

import re
from pathlib import Path

# As mensagens da chamada de saída do semihosting no OpenOCD.
_REPORT = re.compile(
    r"semihosting: (?:\*\*\* )?application "
    r"(?:(?P<normal>exited normally)"
    r"|exited with (?P<status>-?\d+)"
    r"|exited with error"
    r"|exception )"
)
_MAX_STATUS = 255


def program_status(log: Path) -> int | None:
    """Dá o status com que o programa terminou.

    Parameters
    ----------
    log : Path
        O log do OpenOCD da sessão.

    Returns
    -------
    int or None
        O status da última saída anotada, entre 0 e 255; um status que
        não cabe nessa faixa e um erro sem número valem 1. `None` quando
        o programa não terminou ou não há log.
    """
    if not log.is_file():
        return None
    text = log.read_text(encoding="utf-8", errors="replace")
    reports = list(_REPORT.finditer(text))
    if not reports:
        return None
    last = reports[-1]
    if last["normal"]:
        return 0
    status = int(last["status"] or 1)
    return status if 0 <= status <= _MAX_STATUS else 1
