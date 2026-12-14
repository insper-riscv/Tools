"""The macros an ASIC design instantiates, from its platform.

The list is worked out from the sizes of the memory map and the widths
of the pins, not from the netlist, so the check can compare the two.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from riscv_tools import memory_names
from riscv_tools.new_project.asic_design import AsicDesign

Value = int | str
Key = tuple[str, tuple[tuple[str, Value], ...]]
_CONSTANT = re.compile(
    r"constant\s+(\w+)\s*:\s*(?:positive|natural)\s*:=\s*(\d+)\s*;"
)
# Os nomes de conteúdo que a boot_memory e a flash do Memory passam.
BOOT_CONTENT = "./boot_memory_init.mif"
FLASH_CONTENT = "./init.mif"


@dataclass(frozen=True)
class Macro:
    """One kind of macro of a design.

    Parameters
    ----------
    name : str
        The cell.
    generics : tuple of tuple of (str, int or str)
        Its generics, sorted by name.
    instances : int
        How many of these the design has.
    """

    name: str
    generics: tuple[tuple[str, Value], ...]
    instances: int

    def as_json(self) -> dict[str, object]:
        """Write the macro as the manifest does."""
        return {
            "name": self.name,
            "generics": dict(self.generics),
            "instances": self.instances,
        }


def grouped(found: Iterable[Key]) -> tuple[Macro, ...]:
    """Count equal macros, sorted by name and generics."""
    counted = Counter(found)
    return tuple(
        Macro(name, generics, counted[name, generics])
        for name, generics in sorted(counted, key=repr)
    )


def key(name: str, **generics: Value) -> Key:
    """Identify a macro by its cell and generics."""
    return name, tuple(sorted(generics.items()))


def _sizes(package: str) -> dict[str, int]:
    """Read the sizes of the memories from the package of the map."""
    package = memory_names.legacy(package)
    found = {name: int(value) for name, value in _CONSTANT.findall(package)}
    wanted = (
        "BOOT_MEMORY_SIZE_BYTES",
        "FLASH_STORAGE_BYTES",
        "RAM_STORAGE_BYTES",
    )
    missing = [name for name in wanted if name not in found]
    if missing:
        raise ValueError(f"the map package lacks {', '.join(missing)}")
    return found


def _rom(size_bytes: int, content: str) -> Key:
    """Identify a mask ROM of 32-bit words."""
    words = size_bytes // 4
    return key(
        "rom_1r",
        word_count=words,
        address_width=(words - 1).bit_length(),
        data_width=32,
        init_file=content,
    )


def declared_macros(design: AsicDesign, package: str) -> tuple[Macro, ...]:
    """List the macros a design has to keep as black boxes.

    Parameters
    ----------
    design : AsicDesign
        The design.
    package : str
        The text of the package of the memory map.

    Returns
    -------
    tuple of Macro
        The BOOT_MEMORY ROM, the two read ports of the FLASH, the SRAM
        of the data and the banks of I/O cells.
    """
    sizes = _sizes(package)
    flash = _rom(sizes["FLASH_STORAGE_BYTES"], FLASH_CONTENT)
    words = sizes["RAM_STORAGE_BYTES"] // 4
    found = [
        _rom(sizes["BOOT_MEMORY_SIZE_BYTES"], BOOT_CONTENT),
        flash,
        flash,
        key(
            "sram_1rw",
            word_count=words,
            address_width=(words - 1).bit_length(),
            data_width=32,
            byte_lanes=4,
        ),
    ]
    pins = design.top.pins
    found += [
        key("io_pad_bidir", width=width)
        for width in (pins.switches, pins.keys)
        if width
    ]
    return grouped(found)
