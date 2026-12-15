"""Defaults for zeroing data memory over JTAG.."""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "quartus": {
        # Instance index Quartus' In-System Memory Content Editor
        # assigns to the RAM debug tap. 1 is the common case (data
        # memory instantiated right after instruction memory).
        "data_mem_instance": 1,
    },
    "memory": {
        # data memory depth (in words), project-specific.
        "data_words": None,
    },
}
