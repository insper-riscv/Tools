"""Dados comuns dos testes do `new-project`."""

from typing import Any

from catalog_support import SDRAM_CHIP

# Chip de SDRAM de 64 MiB com o nome do da DE0-CV.
CHIP: dict[str, Any] = {**SDRAM_CHIP, "chip": "IS42S16320D-7"}


def vga() -> dict[str, Any]:
    """Monta o papel `video` de uma saída VGA de 4 bits por canal."""
    mode = "640x480@60"
    return {
        "kind": "vga",
        "channel_bits": 4,
        "signals": "VGA",
        "default_mode": mode,
        "modes": [mode],
    }
