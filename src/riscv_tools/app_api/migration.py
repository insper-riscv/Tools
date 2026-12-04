"""As pendências de uma migração no `platform show|apply|check`."""

from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

from riscv_tools.app_api.envelope import ApiError, Problem
from riscv_tools.migrate import pending

CODE = "migration"


def ledger_of(platform: Path) -> pending.Ledger | None:
    """Lê as pendências de uma plataforma.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.

    Returns
    -------
    Ledger or None
        None quando o projeto não veio de uma migração.

    Raises
    ------
    ApiError
        `invalid_platform` quando o arquivo de pendências não se lê.
    """
    try:
        return pending.read(platform)
    except ValueError as error:
        raise ApiError("invalid_platform", str(error)) from error


def problems(ledger: pending.Ledger | None) -> list[Problem]:
    """Escreve cada pendência aberta como um achado."""
    if ledger is None:
        return []
    return [
        Problem(
            str(item["severity"]),
            f"[{item['id']}] {item['message']}",
            CODE,
            tuple(item["path"] or ()),
        )
        for item in ledger.items
    ]


def blocked(ledger: pending.Ledger | None) -> bool:
    """Diz se uma pendência impede a geração do hardware."""
    return ledger is not None and bool(ledger.blocking)


def after(
    platform: Path,
    resolved: Collection[str],
    changed: Collection[Sequence[str | int]],
) -> pending.Ledger | None:
    """Dá as pendências que restam depois de um `apply`.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.
    resolved : Collection of str
        As pendências que o pedido deu por resolvidas.
    changed : Collection of sequence
        Os caminhos que o pedido escreveu.

    Returns
    -------
    Ledger or None
        None quando o projeto não veio de uma migração.

    Raises
    ------
    ApiError
        `invalid_request` quando o pedido cita uma pendência que não
        está aberta.
    """
    ledger = ledger_of(platform)
    if ledger is None:
        if resolved:
            raise ApiError("invalid_request", "there is nothing to resolve")
        return None
    try:
        return pending.remaining(ledger, resolved, changed)
    except ValueError as error:
        raise ApiError("invalid_request", str(error)) from error


def items(ledger: pending.Ledger | None) -> list[dict[str, Any]]:
    """Lista as pendências abertas na forma do contrato."""
    return [] if ledger is None else list(ledger.items)
