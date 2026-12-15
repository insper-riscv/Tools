"""What the tests of the FreeRTOS files share."""

from typing import Any

from support import MAP_REGIONS, MAP_RESERVED

SECTION: dict[str, Any] = {
    "ld": "out/freertos.ld",
    "crt0": "out/crt0.S",
    "atomics": "out/atomics.c",
    "instr": "INSTR",
    "data": "DATA",
    "data_limit": "stdout",
}


def freertos_platform(**section: Any) -> dict[str, Any]:
    """Make a platform with a `generate.freertos` section.

    Parameters
    ----------
    **section : Any
        The keys that replace the ones of `SECTION`; a None value drops
        its key.

    Returns
    -------
    dict of {str: Any}
        The platform of the memory map of the tests.
    """
    merged = {**SECTION, **section}
    return {
        "regions": MAP_REGIONS,
        "reserved": MAP_RESERVED,
        "boot": {"entry": "0x800", "wait_restart": "0x100"},
        "generate": {
            "freertos": {
                key: value
                for key, value in merged.items()
                if value is not None
            }
        },
    }
