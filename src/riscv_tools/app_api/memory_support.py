"""Diz que memórias cada lado de uma placa aceita.

O app lê `memory_support` de cada placa no `describe`, em vez de
deduzir o suporte pela versão dos Tools. A chave tem `instructions` e
`data`, cada um com `max_memories` e a lista `types`, e `shared_chips`,
os chips que os dois lados dividem, cada um com o seu `offset`. O
significado de cada campo está em `docs/pt-br/modules/app_api.md`.
`max_memories` nulo é sem limite fixo: quem limita é um de cada chip e
os blocos da FPGA.
"""

from typing import Any

from riscv_tools.board_schema import Board

_ONCHIP = "onchip"


def _type(
    kind: str,
    *,
    single: bool,
    combined: bool,
    most: int | None = 1,
    **more: str | None,
) -> dict[str, Any]:
    """Descreve um tipo num lado."""
    return {
        "type": kind,
        "max": most,
        "alone": single,
        "combined": combined,
        "position": more.get("position"),
        "cache": kind != _ONCHIP,
        "needs_cache": more.get("needs_cache"),
        "loader": more.get("loader"),
        "host_access": more.get("host_access"),
    }


def _instructions(chips: set[str]) -> list[dict[str, Any]]:
    """Lista os tipos das instruções."""
    found = [
        _type(
            "emulated", single=True, combined=True, most=None, loader="first"
        ),
        # Dentro do núcleo, só como a primeira.
        _type(
            _ONCHIP,
            single=True,
            combined=True,
            position="first",
            loader="first",
        ),
    ]
    if "nor" in chips:
        found.append(
            _type("flash", single=True, combined=True, loader="first")
        )
    found += [
        _type(kind, single=True, combined=True, loader="any")
        for kind in ("sdram", "sram")
        if kind in chips
    ]
    return found


def _data(chips: set[str]) -> list[dict[str, Any]]:
    """Lista os tipos dos dados."""
    found = [
        _type(
            "emulated",
            single=True,
            combined=True,
            most=None,
            host_access="always",
        ),
        _type(
            _ONCHIP,
            single=True,
            combined=True,
            most=None,
            host_access="always",
        ),
    ]
    found += [
        _type(kind, single=True, combined=True, host_access="always")
        for kind in ("sdram", "sram")
        if kind in chips
    ]
    return found


def of_board(board: Board) -> dict[str, Any]:
    """Descreve as memórias que uma placa aceita em cada lado.

    Parameters
    ----------
    board : Board
        A placa do catálogo.

    Returns
    -------
    dict of {str: Any}
        `instructions`, `data` e `shared_chips`.
    """
    chips = set(board.memories)
    return {
        "instructions": {"max_memories": None, "types": _instructions(chips)},
        "data": {"max_memories": None, "types": _data(chips)},
        "shared_chips": sorted(chips & {"sdram", "sram"}),
    }
