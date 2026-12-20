"""Registra os cabos de um host no inventário dele (`scan --save`)."""

from dataclasses import replace

from riscv_tools.board.inventory import Inventory, InventoryEntry
from riscv_tools.board.scan import CableReport

MOVED = "moved: "
"""Início da nota de uma entrada que assumiu a porta do cabo movido."""


def _new_id(board: str, host: str, taken: set[str]) -> str:
    """Escolhe o id `<placa>-<host>`, numerado, de uma entrada nova."""
    base = f"{board}-{host}"
    if base not in taken:
        return base
    number = 2
    while f"{base}-{number}" in taken:
        number += 1
    return f"{base}-{number}"


def _board_for(
    report: CableReport, port: str, assign: dict[str, str]
) -> str | None:
    """Dá a placa certa de um cabo, ou None."""
    chosen = assign.get(port)
    if chosen is not None:
        return chosen if chosen in report.candidates else None
    return report.candidates[0] if len(report.candidates) == 1 else None


def _stale_entry(
    entries: list[InventoryEntry], reports: list[CableReport], board: str
) -> int | None:
    """Acha a única entrada de uma placa cuja porta está sem cabo.

    Uma placa cujo cabo mudou de porta deixa uma entrada a que nenhum
    cabo responde, e a porta nova toma o lugar dela. Mais de uma entrada
    assim seria adivinhação, e a função retorna None.
    """
    present = {r.port for r in reports if r.port is not None}
    stale = [
        i
        for i, e in enumerate(entries)
        if e.board == board and e.usb_path and e.usb_path not in present
    ]
    return stale[0] if len(stale) == 1 else None


def _register_one(
    report: CableReport,
    reports: list[CableReport],
    entries: list[InventoryEntry],
    host: str,
    assign: dict[str, str],
) -> str | None:
    """Registra um cabo no lugar ou diz por que ele fica de fora.

    A placa movida mantém o id, e uma placa nova recebe um id novo.
    """
    if report.port is None:
        return f"{report.cable.name}: no USB port path, not saved"
    board = _board_for(report, report.port, assign)
    if board is None:
        options = ", ".join(report.candidates)
        return (
            f"{report.cable.name} at {report.port} may be {options}: "
            f"say which with --assign {report.port}=BOARD"
        )
    moved = _stale_entry(entries, reports, board)
    if moved is not None:
        old = entries[moved]
        entries[moved] = replace(old, usb_path=report.port)
        return f"{MOVED}{old.id} from {old.usb_path} to {report.port}"
    ident = _new_id(board, host, {e.id for e in entries})
    entries.append(InventoryEntry(ident, board, report.port))
    return None


def register(
    inventory: Inventory,
    reports: list[CableReport],
    assign: dict[str, str],
) -> tuple[Inventory, list[str]]:
    """Acrescenta ao inventário os cabos que ele não cobre.

    Um cabo é registrado quando a porta é conhecida, nenhuma entrada tem
    a porta e a placa é certa. Ela é a única candidata ou a que o
    usuário atribuiu à porta. Um cabo com várias candidatas e sem
    atribuição fica de fora e é relatado.

    Parameters
    ----------
    inventory : Inventory
        O inventário atual.
    reports : list of CableReport
        A varredura do host.
    assign : dict of {str: str}
        Placa por caminho de porta, a resposta do usuário para cabos
        ambíguos.

    Returns
    -------
    tuple of (Inventory, list of str)
        O novo inventário e uma nota por cabo deixado de fora ou por
        entrada que assumiu a porta do cabo movido (essa nota começa com
        `MOVED`).
    """
    entries = list(inventory.entries)
    notes: list[str] = []
    for report in reports:
        if report.entry is not None or report.problem is not None:
            continue
        note = _register_one(report, reports, entries, inventory.host, assign)
        if note is not None:
            notes.append(note)
    return replace(inventory, entries=tuple(entries)), notes
