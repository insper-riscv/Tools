"""The memories a new platform starts with, derived from the catalog.

The choice follows what the platforms of the boards use: the FLASH is
emulated in the block RAM of the FPGA, and the RAM is the SDRAM of the
board when the catalog knows the phase of its clock, else blocks of the
FPGA. The sizes of what is emulated follow the number of RAM blocks.
"""

from dataclasses import dataclass

from riscv_tools.board_schema import Board, Catalog

KIB = 1024
SDRAM = "sdram"
EMULATED = "emulated"
# A partir desta quantidade de blocos de RAM do FPGA a FLASH emulada
# grande e a RAM emulada grande cabem junto das caches.
LARGE_BLOCKS = 128
LARGE_FLASH = 124 * KIB
LARGE_RAM = 64 * KIB
SMALL_FLASH = 12 * KIB
SMALL_FLASH_WITH_SDRAM = 28 * KIB
SMALL_RAM = 8 * KIB


@dataclass(frozen=True)
class BoardDefaults:
    """The memories a new platform of a board starts with.

    Parameters
    ----------
    ram_kind : str
        `sdram` or `emulated`.
    flash_bytes : int
        Size of the emulated FLASH.
    ram_bytes : int
        Size of the RAM; the whole SDRAM when it is the RAM.
    """

    ram_kind: str
    flash_bytes: int
    ram_bytes: int


def sdram_bytes(board: Board, catalog: Catalog) -> int:
    """Give the bytes of the SDRAM a platform can use.

    Parameters
    ----------
    board : Board
        The board.
    catalog : Catalog
        The catalog that holds the chips.

    Returns
    -------
    int
        The capacity of all the chips; 0 when the board has no SDRAM
        or the catalog does not know its chip or its clock phase.
    """
    memory = board.memories.get(SDRAM)
    if memory is None or memory.chip is None or memory.clk_phase_ps is None:
        return 0
    chip = catalog.load_chip(memory.chip)
    return chip.words * chip.width // 8 * memory.chips


def board_defaults(board: Board, catalog: Catalog) -> BoardDefaults:
    """Choose the memories of a new platform.

    Parameters
    ----------
    board : Board
        The board.
    catalog : Catalog
        The catalog that holds the chips.

    Returns
    -------
    BoardDefaults
        The kind of the RAM and the sizes.
    """
    large = (board.resources.block_ram.total or 0) >= LARGE_BLOCKS
    external = sdram_bytes(board, catalog)
    if external:
        flash = LARGE_FLASH if large else SMALL_FLASH_WITH_SDRAM
        return BoardDefaults(SDRAM, flash, external)
    if large:
        return BoardDefaults(EMULATED, LARGE_FLASH, LARGE_RAM)
    return BoardDefaults(EMULATED, SMALL_FLASH, SMALL_RAM)
