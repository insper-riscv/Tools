"""Lê uma plataforma ASIC e recusa o que o alvo não tem."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from riscv_tools import memory_map
from riscv_tools.memory_map.core import peripheral_list
from riscv_tools.new_project.naming import snake
from riscv_tools.new_project.spec import ASIC
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides
from riscv_tools.top_generator.asic import (
    AsicPins,
    AsicTop,
    clock_plan,
    entity_name,
)

# Os periféricos que o SoC traz dentro dele e o topo ASIC liga a pinos.
SOC_PERIPHERALS = ("UART", "CLINT", "PLIC", "SWITCHES", "KEYS", "DISPLAY")
# Larguras de um papel quando a plataforma não as escreve em `asic`.
DEFAULT_PINS = {"switches": 10, "keys": 4, "display": 6}
_PIN_LIMITS = {"switches": 32, "keys": 32, "display": 8}


@dataclass(frozen=True)
class AsicDesign:
    """O projeto de uma plataforma ASIC.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.
    platform_file : Path
        O `platform.yaml`.
    top : AsicTop
        Aquilo de que o topo é escrito.
    overrides : RunOverrides
        As opções globais da linha de comando.
    """

    root: Path
    platform_file: Path
    top: AsicTop
    overrides: RunOverrides = NO_OVERRIDES

    @property
    def folder(self) -> Path:
        """A pasta da plataforma."""
        return self.platform_file.parent

    @property
    def slug(self) -> str:
        """Nome da pasta da plataforma."""
        return self.folder.name

    @property
    def component(self) -> str:
        """Componente do topo no `paths.yaml`."""
        return f"Project/{snake(self.slug)}_asic"

    @property
    def top_file(self) -> Path:
        """Onde o topo é escrito."""
        return self.folder / f"{self.top.entity}.vhd"


def section(container: dict[str, Any], name: str) -> dict[str, Any]:
    """Devolve um mapeamento da plataforma, vazio se não existir."""
    return cast("dict[str, Any]", container.get(name) or {})


def _unsupported(platform: dict[str, Any]) -> list[str]:
    """Lista o que a plataforma pede e o alvo ASIC não tem."""
    memory = section(platform, "memory")
    found = [
        f"a {side} on the bus (only on-chip memories)"
        for side in ("instr", "data")
        if section(memory, side).get("external")
    ]
    found += [
        f"the {cache}"
        for cache in ("icache", "dcache")
        if section(memory, cache).get("enabled")
    ]
    if platform.get("console", "jtag") != "pins":
        found.append("a console other than pins (no Virtual JTAG)")
    if section(platform, "io").get("video"):
        found.append("video")
    for entry in peripheral_list(platform):
        name = str(entry["name"])
        if name not in SOC_PERIPHERALS and entry.get("kind") != "timer":
            found.append(f"the peripheral {name}")
    return found


def _width(widths: dict[str, Any], listed: set[str], role: str) -> int:
    """Devolve a largura de um papel de E/S, 0 quando não listado."""
    name = role.upper()
    if name not in listed:
        return 0
    value = widths.get(role, DEFAULT_PINS[role])
    limit = _PIN_LIMITS[role]
    if not isinstance(value, int) or not 1 <= value <= limit:
        raise ValueError(f"asic.{role} must be an integer from 1 to {limit}")
    return value


def _pins(platform: dict[str, Any]) -> AsicPins:
    """Lê as larguras dos papéis de E/S."""
    widths = section(platform, "asic")
    listed = {str(entry["name"]) for entry in peripheral_list(platform)}
    return AsicPins(
        _width(widths, listed, "switches"),
        _width(widths, listed, "keys"),
        _width(widths, listed, "display"),
    )


def load_design(
    root: Path,
    platform_file: Path,
    overrides: RunOverrides = NO_OVERRIDES,
) -> AsicDesign:
    """Lê o projeto de uma plataforma ASIC.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.
    platform_file : Path
        O `platform.yaml`.
    overrides : RunOverrides, optional
        As opções globais da linha de comando.

    Returns
    -------
    AsicDesign
        O projeto.

    Raises
    ------
    ValueError
        Se a plataforma não for ASIC ou pedir o que o alvo não tem.
    """
    platform = memory_map.load_platform(platform_file, overrides)
    if platform.get("target") != ASIC:
        raise ValueError(f"{platform_file.name}: the target is not asic")
    refused = _unsupported(platform)
    if refused:
        raise ValueError(
            f"the asic target does not have: {', '.join(refused)}"
        )
    clock_plan(platform)
    package = section(section(platform, "generate"), "vhdl").get("package")
    if not package:
        raise ValueError("generate.vhdl.package is required")
    top = AsicTop(
        platform,
        entity_name(platform_file.parent.name),
        str(package),
        _pins(platform),
        platform_file.parent,
    )
    return AsicDesign(root, platform_file, top, overrides)
