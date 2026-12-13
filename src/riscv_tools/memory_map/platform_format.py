"""Read the blocks of a platform YAML into what the Tools use inside.

A platform file describes the core (`core`), the memories (`memory`) and
the peripherals (`peripherals`) in blocks. `normalize` derives from them
the profile and extras (see `riscv_tools.memory_map.core_profile`) and
the regions, the four memory choices and the list of peripherals (see
`riscv_tools.memory_map.layout`), and refuses the keys they replace.
"""

from pathlib import Path
from typing import Any, cast

from riscv_tools import names
from riscv_tools.memory_map.core_profile import normalize as normalize_core
from riscv_tools.memory_map.groups import resolve as resolve_groups
from riscv_tools.memory_map.layout import normalize_layout


def normalize(
    data: dict[str, Any], platform_file: Path, *, replaced: bool = False
) -> None:
    """Derive the internal keys of a platform just read.

    Parameters
    ----------
    data : dict of {str: Any}
        The platform as read, changed in place.
    platform_file : Path
        The platform YAML, which `profiles` is relative to.
    replaced : bool, optional
        True when `--profile` replaces the profile.

    Raises
    ------
    ValueError
        If a block is not valid, an old key is still there or the two
        names of a field of a peripheral have different values.
    """
    normalize_core(data, platform_file, replaced=replaced)
    _current_peripheral_fields(data)
    normalize_layout(data)
    resolve_groups(data, platform_file)


def _current_peripheral_fields(data: dict[str, Any]) -> None:
    """Give the fields of the peripherals their current names."""
    block: Any = data.get("peripherals")
    if not isinstance(block, dict):
        return
    data["peripherals"] = {
        name: names.with_current_keys(
            cast("dict[str, Any]", entry),
            names.PERIPHERAL_FIELDS,
            f"peripheral {name}",
        )
        if isinstance(entry, dict)
        else entry
        for name, entry in cast("dict[str, object]", block).items()
    }
