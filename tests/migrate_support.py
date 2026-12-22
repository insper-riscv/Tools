"""Uma base pequena e um projeto de origem para a migração."""

from pathlib import Path
from typing import Any, cast

import yaml
from catalog_support import FAMILY, NOR_CHIP, SDRAM_CHIP
from new_project_support import (
    git,
    vga,
    workspace_of,
    write,
    write_platform_data,
)
from support import profile_matrix

BOARDS = Path(__file__).parent / "fixtures" / "boards"
FOLDER = "src/cyclone-iv-e/x"
# Os chips das placas de teste e o número de palavras de 16 bits.
SDRAMS = {
    "IS42S16320D-7": 33554432,
    "IS42S16320B-7": 33554432,
    "IS42S16160B-7": 16777216,
}
PS2 = [
    {"clk": "PS2_CLK", "dat": "PS2_DAT"},
    {"clk": "PS2_CLK2", "dat": "PS2_DAT2"},
]
SD = {"clk": "SD_CLK", "cmd": "SD_CMD", "dat": "SD_DATA[3:0]"}
BUSES: dict[str, dict[str, Any]] = {
    "de0-cv": {"ps2": PS2, "sd": SD},
    "de0-nano": {},
    "de2-115": {
        "ps2": PS2,
        "sd": SD,
        "i2c": {"scl": "I2C_SCLK", "sda": "I2C_SDAT"},
    },
}
PLATFORM = """\
# Platform X (x), created by `riscv-tools new-project`.
platform: x
board: auto
boards: [de2-115]
top: Project/x_board
core:
  xlen: 32
  base: I
  extensions: [Zicsr, Zifencei]
profiles: ../../../Core/profiles/matrix.yaml
memory:
  boot: {base: 0x00000000, size: 4K}
  instructions:
    - type: flash   # a NOR
      base: 0x00001000
      size: 1020K
      on_bus: true
  data:
    - type: sdram
      base: 0x40000000
      size: 128M
      on_bus: true
reserved:
  stdout: {base: 0x47FFFBE0, size: 1K+8}
  tohost: {base: 0x47FFFFE8, size: 8}
  fromhost: {base: 0x47FFFFF0, size: 8}
boot: {entry: 0x00001000, wait_restart: 0x00000100}
clocks:
  core: {mhz: 50, phase_ps: 8250}
  fetch: {mhz: 50, phase_ps: 0}
  mem: {mhz: 100}
console: pins
io:
  video: {width: 800, height: 600}
peripherals:
  UART: {base: 0xC0000000, size: 1K}
  LEDR: {kind: gpio, role: leds, base: 0x80002000, groups: solo}
  GPIO: {kind: gpio, role: gpio, base: 0x80001000, groups: [[0, 35]]}
  KBD: {kind: ps2, base: 0x80007000, device: keyboard}
  I2C0: {kind: i2c, base: 0x8000C000}
generate:
  vhdl: {path: src/cyclone-iv-e/x/x_map_pkg.vhd, package: x_map_pkg}
  config_pkg: {path: src/cyclone-iv-e/x/config_pkg.vhd}
"""
CONFIG = """\
# Configuração da plataforma x, created by `riscv-tools new-project`.
extends: ../../../Platform/config/data-sdram.yaml

toolchain:
  specs: src/cyclone-iv-e/x/runtime/rv32im-fpga-bank-a.specs
memory_map: platform.yaml
paths:
  sources:
    - Platform/runtime/_exit.c
    - Platform/runtime/pins/stdio.c
    - src/cyclone-iv-e/x/extra.c
  include_dir: src/cyclone-iv-e/x/runtime
"""


def _board(name: str) -> str:
    """Escreve uma placa de teste com os `buses` e o vídeo."""
    data = cast(
        "dict[str, Any]",
        yaml.safe_load((BOARDS / name / "board.yaml").read_text()),
    )
    data["buses"] = BUSES[name]
    data["io"].pop("video", None)
    if name != "de0-nano":
        data["io"]["video"] = vga()
    if name == "de2-115":
        data["io"]["video"]["modes"] = ["640x480@60", "800x600@60"]
        data["console"]["uart"] = {"rx": "UART_RXD", "tx": "UART_TXD"}
    return yaml.safe_dump(data)


def _mode(width: int, height: int, clock: float) -> dict[str, Any]:
    """Escreve um modo de vídeo do catálogo."""
    return {
        "pixel_clock_mhz": clock,
        "horizontal": {
            "visible": width,
            "front_porch": 16,
            "sync": 96,
            "back_porch": 48,
            "total": width + 160,
            "polarity": "negative",
        },
        "vertical": {
            "visible": height,
            "front_porch": 10,
            "sync": 2,
            "back_porch": 33,
            "total": height + 45,
            "polarity": "negative",
        },
    }


def base_of(root: Path) -> Path:
    """Escreve uma base com três placas."""
    workspace_of(root)
    write_platform_data(root, "de0-nano")
    write_platform_data(root, "de2-115")
    write_platform_data(root, "de0-cv")
    boards = root / "Platform/boards"
    for name in BUSES:
        write(boards / name / "board.yaml", _board(name))
    for family in ("cyclone-v", "cyclone-iv-e"):
        data = {**FAMILY, "family": family}
        write(boards / f"families/{family}.yaml", yaml.safe_dump(data))
    write(
        boards / "video-modes.yaml",
        yaml.safe_dump(
            {
                "modes": {
                    "640x480@60": _mode(640, 480, 25.175),
                    "800x600@60": _mode(800, 600, 40.0),
                }
            }
        ),
    )
    for name, words in SDRAMS.items():
        organization = {**SDRAM_CHIP["organization"], "words": words}
        chip = {**SDRAM_CHIP, "chip": name, "organization": organization}
        write(root / f"Memory/chips/{name}.yaml", yaml.safe_dump(chip))
    for name in ("S29GL064N90", "IS61WV102416BLL-10"):
        chip = {**NOR_CHIP, "chip": name}
        write(root / f"Memory/chips/{name}.yaml", yaml.safe_dump(chip))
    # A cópia da base é reconhecida pelo commit da Platform.
    git(root / "Platform", "init", "--quiet", "--initial-branch=main")
    git(root / "Platform", "add", ".")
    git(root / "Platform", "commit", "--quiet", "-m", "base")
    return root


def project_of(root: Path, platform: str = PLATFORM) -> Path:
    """Escreve um projeto da DE2-115 com uma aplicação em C."""
    workspace = root / "hardware"
    folder = workspace / FOLDER
    matrix = yaml.safe_dump(profile_matrix("rv32i"))
    write(workspace / "Core/profiles/matrix.yaml", matrix)
    write(folder / "platform.yaml", platform)
    write(folder / "config.yaml", CONFIG)
    write(folder / "extra.c", "int extra;\n")
    write(folder / "config_pkg.vhd", "-- gerado\n")
    write(workspace / "Platform/paths.yaml", "repository: Platform\n")
    write(
        root / "project.yaml",
        f"name: X\nslug: x\nboard: de2-115\nrepo: hardware\nplatform: "
        f"{FOLDER}\n",
    )
    write(root / "README.md", "Projeto criado por `riscv-tools new-project`.")
    write(
        root / "software/c/rv32.toml",
        '[project]\nname = "c"\nlanguage = "c"\n'
        f'config = "../../hardware/{FOLDER}/config.yaml"\n',
    )
    write(root / "software/c/src/main.c", "int main(void) {}\n")
    write(root / "software/c/build/c.mif", "saída\n")
    write(root / "NOTAS.txt", "minhas notas\n")
    return root


def snapshot(folder: Path) -> dict[str, tuple[bytes, int]]:
    """Fotografa o conteúdo e a hora de cada arquivo de uma pasta."""
    return {
        path.relative_to(folder).as_posix(): (
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
