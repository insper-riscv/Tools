"""Say whether a platform needs the generics of its profile.

`generate-memory-map` and `check-memory-map` answer the question the
same way, so a platform that one refuses the other refuses too.
"""

from typing import Any

from riscv_tools.memory_map import interrupts
from riscv_tools.memory_map import memory as memory_choice
from riscv_tools.memory_map.core import address_bits
from riscv_tools.memory_map.profile import xlen_of


def needs_profile(platform: dict[str, Any], wanted: dict[str, Any]) -> bool:
    """Say whether the checks and the files need the profile generics.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    wanted : dict of {str: Any}
        The `generate` section.

    Returns
    -------
    bool
        True with a `memory` or `interrupts` section, with a
        `config_pkg` to write, or when `address_bits` is below the
        register width (V-A5 needs the access faults of the profile).
    """
    if (
        memory_choice.declared(platform)
        or interrupts.declared(platform)
        or "config_pkg" in wanted
    ):
        return True
    try:
        return address_bits(platform) < xlen_of(platform)
    except ValueError:
        return False
