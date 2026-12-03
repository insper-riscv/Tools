"""Dados comuns dos testes do `new-project`."""

from pathlib import Path
from typing import Any

import yaml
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


TARGET_FILE = Path(__file__).parent / "fixtures/platform_data/fpga.yaml"
# Memórias de um projeto novo em cada placa de teste.
DEFAULTS: dict[str, tuple[str, str, str]] = {
    "de0-cv": ("124K", "sdram", "64M"),
    "de0-nano": ("28K", "sdram", "32M"),
    "de2-115": ("124K", "sdram", "128M"),
    "mkr-vidor-4000": ("12K", "emulated", "8K"),
}


def write_platform_data(workspace: Path, board: str) -> None:
    """Escreve o alvo e os padrões de uma placa na `Platform`."""
    rom, kind, ram = DEFAULTS[board]
    target = workspace / "Platform/targets/fpga.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(TARGET_FILE.read_text())
    folder = workspace / "Platform/boards" / board
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "defaults.yaml").write_text(
        yaml.safe_dump(
            {
                "board": board,
                "memory": {
                    "instructions": {"type": "emulated", "size": rom},
                    "data": {"type": kind, "size": ram},
                },
            }
        )
    )
