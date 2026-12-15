"""What the rules compare: the platform, one board and its catalog."""

from dataclasses import dataclass, field
from typing import Any, ClassVar

from riscv_tools.board_schema import (
    Board,
    Chip,
    Family,
    Pin,
    PlatformBoardFields,
    VideoMode,
)
from riscv_tools.board_schema.delegate import Delegate
from riscv_tools.board_schema.platform_fields import MemoryUse
from riscv_tools.fit_estimate.table import CalibrationTable
from riscv_tools.memory_map.core import platform_list
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.parts import Part, data_parts, parts

# A chave de `memories` do board.yaml para cada dispositivo do platform.
BOARD_KEY = {
    "sdram": "sdram",
    "sram": "sram",
    "nor": "nor",
    "flash-interna": "onchip_flash",
    "serial": "serial_flash",
}
DEVICE_OF = {key: device for device, key in BOARD_KEY.items()}
DEVICE_LABEL = {
    "sdram": "SDRAM",
    "sram": "SRAM",
    "nor": "NOR",
    "flash-interna": "internal FLASH",
    "serial": "serial FLASH",
}


@dataclass(frozen=True)
class Region:
    """A region behind the external port of the core.

    Parameters
    ----------
    name : str
        The region name.
    base : int
        The first address.
    size : int
        The bytes.
    memory : str
        `rom` or `ram`.
    """

    name: str
    base: int
    size: int
    memory: str


@dataclass(frozen=True)
class BoardCatalog:
    """What the catalog says about the board the platform is checked on.

    Parameters
    ----------
    family : Family
        The family of the board.
    chips : dict of str to Chip
        The chips the board carries, keyed by name.
    pins : list of Pin or None
        The signals of the board; None when the file was not read.
    calibrated : bool
        Whether the calibration file of the family exists.
    table : CalibrationTable or None
        The calibration table of the family; None without the file.
    video_modes : dict of str to VideoMode
        The catalog of video modes, read when the platform asks for
        video.
    """

    family: Family
    chips: dict[str, Chip]
    pins: list[Pin] | None = None
    calibrated: bool = False
    table: CalibrationTable | None = None
    video_modes: dict[str, VideoMode] = field(
        default_factory=dict[str, VideoMode]
    )


@dataclass(frozen=True)
class Context:
    """A platform against one board.

    Every field of `catalog` is also a read-only attribute of the
    context (`ctx.family` reads `ctx.catalog.family`).

    Parameters
    ----------
    platform : dict of str to Any
        The loaded platform, for the map.
    fields : PlatformBoardFields
        The board fields of the platform.
    board : Board
        The board.
    catalog : BoardCatalog
        The family, the chips, the pins, the calibration and the video
        modes of the board.
    needs : tuple of str
        The board resource types the closure of the top needs.
    accept_inferred_pins : bool
        Whether a pin that is only inferred may be used.
    regions : list of Region
        The regions behind the external memories.
    """

    platform: dict[str, Any]
    fields: PlatformBoardFields
    board: Board
    catalog: BoardCatalog
    needs: tuple[str, ...] = ()
    accept_inferred_pins: bool = False
    regions: list[Region] = field(default_factory=list[Region])

    family: ClassVar[Delegate[Family]] = Delegate("catalog")
    chips: ClassVar[Delegate[dict[str, Chip]]] = Delegate("catalog")
    pins: ClassVar[Delegate[list[Pin] | None]] = Delegate("catalog")
    calibrated: ClassVar[Delegate[bool]] = Delegate("catalog")
    table: ClassVar[Delegate[CalibrationTable | None]] = Delegate("catalog")
    video_modes: ClassVar[Delegate[dict[str, VideoMode]]] = Delegate("catalog")

    def used_devices(self) -> dict[str, MemoryUse]:
        """List the memories the platform realizes with a device.

        Returns
        -------
        dict of str to MemoryUse
            `rom` and `ram` whose backend is `dispositivo`.
        """
        return {
            key: use
            for key, use in self.fields.memories.items()
            if use.backend == "dispositivo" and use.device is not None
        }

    def chip_of(self, device: str) -> Chip | None:
        """Find the chip of a kind of device on the board.

        Parameters
        ----------
        device : str
            A device of the platform vocabulary.

        Returns
        -------
        Chip or None
            The chip; None when the board lacks the memory or it has
            none in the catalog.
        """
        memory = self.board.memories.get(BOARD_KEY[device])
        return None if memory is None else self.chips.get(memory.chip or "")

    def capacity(self, device: str) -> int | None:
        """Give the bytes the board has of one kind of device.

        Parameters
        ----------
        device : str
            A device of the platform vocabulary.

        Returns
        -------
        int or None
            The bytes; None when the board lacks the device or the size
            is not known.
        """
        memory = self.board.memories.get(BOARD_KEY[device])
        if memory is None:
            return None
        if memory.bytes is not None:
            return memory.bytes
        chip = self.chip_of(device)
        return None if chip is None else chip.capacity_bytes * memory.chips


def _split(
    found: list[Region], memory: str, name: str, listed: list[Part]
) -> list[Region]:
    """Put the memories of a side in place of its envelope."""
    if not listed:
        return [r for r in found if r.memory == memory]
    return [
        Region(
            f"{name}{part.index or ''}",
            part.base,
            part.size,
            f"{memory}{part.index or ''}",
        )
        for part in listed
    ]


def external_regions(platform: dict[str, Any]) -> list[Region]:
    """List the regions that sit behind the external memories.

    The first region of a platform is the boot memory, which is always
    inside the core; the others are the instruction memory or the data
    memory by their `kind`.

    Parameters
    ----------
    platform : dict of str to Any
        The loaded platform.

    Returns
    -------
    list of Region
        The regions after the boot memory. With several memories on a
        side, one per memory in place of their envelope: `FLASH` of
        `rom`, then `FLASH1` of `rom1` and so on, and `RAM` of `ram`,
        then `RAM1` of `ram1`.
    """
    found = [
        Region(
            str(item["name"]),
            evaluate(item["base"]),
            evaluate(item["size"]),
            "data" if item.get("kind") == "ram" else "instr",
        )
        for item in platform_list(platform, "regions")[1:]
    ]
    return _split(found, "instr", "INSTR", parts(platform)) + _split(
        found, "data", "DATA", data_parts(platform)
    )
