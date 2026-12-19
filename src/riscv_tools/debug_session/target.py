"""What a debug session needs to know about the platform.

The `-march`, the privilege levels and the memory map come from the same
platform YAML that the compile and the simulation read, so none of them
is typed twice.
"""

from dataclasses import dataclass
from pathlib import Path

from riscv_tools.memory_map.core import (
    load_platform,
    peripheral_list,
    platform_list,
)
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.march import (
    extension_names,
    march_of,
    platform_core,
)

#: Bytes, a partir do endereço 0, que o Debug Module do Spike ocupa.
SPIKE_DEBUG_BYTES = 0x1000
_PAGE = 0x1000


@dataclass(frozen=True)
class Region:
    """A span of addresses of the platform.

    Attributes
    ----------
    base : int
        The first address.
    size : int
        The length in bytes.
    """

    base: int
    size: int

    @property
    def end(self) -> int:
        """The first address after the region."""
        return self.base + self.size


@dataclass(frozen=True)
class DebugTarget:
    """The platform as the debugger and the reference simulator see it.

    Attributes
    ----------
    march : str
        The `-march` of the core.
    privileges : str
        The `--priv` of Spike, `m` or `mu`.
    memories : tuple of Region
        The memory regions of the map.
    peripherals : tuple of Region
        The windows of the peripherals.
    """

    march: str
    privileges: str
    memories: tuple[Region, ...]
    peripherals: tuple[Region, ...]


def from_platform(platform_file: Path) -> DebugTarget:
    """Read the debug target off a platform.

    Parameters
    ----------
    platform_file : Path
        The platform YAML.

    Returns
    -------
    DebugTarget
        The `-march`, the privileges and the map.
    """
    platform = load_platform(platform_file)
    core = platform_core(platform)
    memories = tuple(
        Region(evaluate(item["base"]), evaluate(item["size"]))
        for item in platform_list(platform, "regions")
    )
    peripherals = tuple(
        Region(evaluate(item["base"]), evaluate(item["size"]))
        for item in peripheral_list(platform)
    )
    return DebugTarget(
        march=march_of(core),
        privileges="mu" if "u" in extension_names(core) else "m",
        memories=memories,
        peripherals=peripherals,
    )


def spike_regions(memories: tuple[Region, ...]) -> list[tuple[int, int]]:
    """Turn the memory regions into the `-m` of a Spike with debug.

    Spike wants whole 4 KiB pages that do not overlap. A region wholly
    below `SPIKE_DEBUG_BYTES` (the boot memory of the platforms) is left
    out, because the debug module of Spike is there; the program starts
    at the entry of its ELF, so it does not need it.

    Parameters
    ----------
    memories : tuple of Region
        The memory regions of the platform.

    Returns
    -------
    list of (int, int)
        The base and size of each span, in address order.

    Raises
    ------
    ValueError
        A region starts below `SPIKE_DEBUG_BYTES` and goes past it, so
        it cannot be left out.
    """
    spans: list[tuple[int, int]] = []
    for region in sorted(memories, key=lambda item: item.base):
        if region.end <= SPIKE_DEBUG_BYTES:
            continue
        if region.base < SPIKE_DEBUG_BYTES:
            raise ValueError(
                f"the memory at {region.base:#x} overlaps the debug module "
                f"of Spike (0 to {SPIKE_DEBUG_BYTES - 1:#x}); debug this "
                "platform on the simulated JTAG (--target remote-bitbang)"
            )
        low = region.base - region.base % _PAGE
        high = region.end + (-region.end) % _PAGE
        if spans and low <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(high, spans[-1][1]))
        else:
            spans.append((low, high))
    return [(low, high - low) for low, high in spans]
