"""O que as regras da migração sabem das duas placas."""

from dataclasses import dataclass
from pathlib import Path

from riscv_tools.board_schema import Board, Catalog, Family
from riscv_tools.new_project.target_data import (
    BoardDefaults,
    Target,
    load_board_defaults,
    load_target,
)

# O chip de `board.memories` de cada tipo de memória fora da FPGA.
CHIP_OF = {"flash": "nor", "sdram": "sdram", "sram": "sram"}


@dataclass(frozen=True)
class Context:
    """As placas de origem e de destino e os padrões do destino.

    Parameters
    ----------
    source : Board
        A placa do projeto original.
    board : Board
        A placa do projeto novo.
    target : Target
        Os padrões do alvo `fpga` da base nova.
    defaults : BoardDefaults
        As memórias de um projeto novo na placa nova.
    catalog : Catalog
        O catálogo de placas e chips da base nova.
    """

    source: Board
    board: Board
    target: Target
    defaults: BoardDefaults
    catalog: Catalog

    @property
    def family(self) -> Family:
        """A família da placa nova."""
        return self.catalog.load_family(self.board.family)

    def chip_name(self, board: Board, kind: str) -> str:
        """Dá o chip de um tipo de memória numa placa, ou vazio."""
        memory = board.memories.get(CHIP_OF.get(kind, ""))
        return "" if memory is None else str(memory.chip or "")

    def capacity(self, board: Board, kind: str) -> int | None:
        """Dá os bytes que a placa tem de um tipo fora da FPGA.

        Parameters
        ----------
        board : Board
            A placa.
        kind : str
            `flash`, `sdram` ou `sram`.

        Returns
        -------
        int or None
            None quando a placa não tem o chip ou não diz o tamanho.
        """
        memory = board.memories.get(CHIP_OF.get(kind, ""))
        if memory is None:
            return None
        if memory.bytes is not None:
            return memory.bytes
        if not memory.chip:
            return None
        chip = self.catalog.load_chip(memory.chip)
        return chip.capacity_bytes * memory.chips


def load_context(root: Path, source: str, board: str) -> Context:
    """Lê da base de um espaço de trabalho o que as regras consultam.

    Parameters
    ----------
    root : Path
        O espaço de trabalho do projeto novo.
    source : str
        A placa original.
    board : str
        A placa nova.

    Returns
    -------
    Context
        As duas placas e os padrões da nova.
    """
    catalog = Catalog.for_root(root)
    return Context(
        catalog.load_board(source),
        catalog.load_board(board),
        load_target(root, "fpga"),
        load_board_defaults(root, board),
        catalog,
    )
