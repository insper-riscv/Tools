"""Diz que memórias cada lado de uma placa aceita.

O app lê `memory_support` de cada placa no `describe`, em vez de
deduzir o suporte pela versão dos Tools. A chave tem `instructions` e
`data`, cada um com `max_memories` e a lista `types`, `boot` com o
armazenamento da BOOT_MEMORY, `shared_chips`, os chips que os dois
lados dividem, cada um com o seu `offset`, e `logic`, o que a placa
oferece para guardar memória em LUT ou MLAB. O significado de cada
campo está em `docs/pt-br/modules/app_api.md`. `max_memories` nulo é sem
limite fixo: quem limita é um de cada chip e os blocos da FPGA.
"""

from typing import Any

from riscv_tools.board_schema import Board
from riscv_tools.fit_estimate.lut_cost import mlabs_available

_ONCHIP = "onchip"
# Os tipos que o FPGA guarda em blocos de RAM ou em lógica; os chips da
# placa só têm o armazenamento deles.
_STORED = ("emulated", _ONCHIP)
_BLOCK = "block"
_LUT = "lut"
# Bytes que um bloco MLAB guarda numa memória com escrita: quatro blocos
# para cada 32 palavras de 32 bits.
_BYTES_PER_MLAB = 32


def _type(
    kind: str,
    storages: list[str],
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
        "storage": list(storages) if kind in _STORED else [_BLOCK],
    }


def _instructions(
    chips: set[str], storages: list[str]
) -> list[dict[str, Any]]:
    """Lista os tipos das instruções."""
    found = [
        _type(
            "emulated",
            storages,
            single=True,
            combined=True,
            most=None,
            loader="first",
        ),
        # Dentro do núcleo, só como a primeira.
        _type(
            _ONCHIP,
            storages,
            single=True,
            combined=True,
            position="first",
            loader="first",
        ),
    ]
    if "nor" in chips:
        found.append(
            _type(
                "flash", storages, single=True, combined=True, loader="first"
            )
        )
    found += [
        _type(kind, storages, single=True, combined=True, loader="any")
        for kind in ("sdram", "sram")
        if kind in chips
    ]
    return found


def _data(chips: set[str], storages: list[str]) -> list[dict[str, Any]]:
    """Lista os tipos dos dados."""
    found = [
        _type(
            "emulated",
            storages,
            single=True,
            combined=True,
            most=None,
            host_access="always",
        ),
        _type(
            _ONCHIP,
            storages,
            single=True,
            combined=True,
            most=None,
            host_access="always",
        ),
    ]
    found += [
        _type(
            kind,
            storages,
            single=True,
            combined=True,
            host_access="always",
        )
        for kind in ("sdram", "sram")
        if kind in chips
    ]
    return found


def _logic(board: Board) -> dict[str, Any]:
    """Descreve o que a placa oferece para memória em LUT ou MLAB."""
    unit = board.resources.logic.kind
    total = board.resources.logic.total or 0
    blocks = mlabs_available(total, unit)
    return {
        "mlab": unit == "alm",
        "logic_unit": unit,
        "logic_total": total,
        # Estimativa do que cabe com escrita; o `fit` decide.
        "writable_bytes_estimate": blocks * _BYTES_PER_MLAB,
        # Com MLAB o carregador da JTAG regrava a primeira memória de
        # instruções; sem ele ela são duas ROMs e o programa só muda
        # gerando o bitstream de novo.
        "first_instructions_loader": unit == "alm",
        # As demais de instruções e a BOOT_MEMORY são memória de
        # instruções do bitstream.
        "rom_from_bitstream": True,
        # A JTAG (testes, tohost, carga, dump) não alcança a memória de
        # dados em lógica.
        "data_host_access": False,
    }


def of_board(
    board: Board, storages: list[str] | None = None
) -> dict[str, Any]:
    """Descreve as memórias que uma placa aceita em cada lado.

    Parameters
    ----------
    board : Board
        A placa do catálogo.
    storages : list of str, optional
        Onde o FPGA pode guardar uma memória `emulated` ou `onchip` com
        o `Memory` da base; só `block` quando não dá o argumento.

    Returns
    -------
    dict of {str: Any}
        `instructions`, `data`, `boot`, `shared_chips` e `logic`; este
        último é nulo quando a base não tem a memória em lógica.
    """
    chips = set(board.memories)
    kept = list(storages or [_BLOCK])
    return {
        "instructions": {
            "max_memories": None,
            "types": _instructions(chips, kept),
        },
        "data": {"max_memories": None, "types": _data(chips, kept)},
        "boot": {"storage": kept},
        "shared_chips": sorted(chips & {"sdram", "sram"}),
        "logic": _logic(board) if _LUT in kept else None,
    }
