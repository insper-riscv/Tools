"""Testes das memórias dentro do núcleo no topo de placa."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import platform_file, top_of
from support import check_in, check_not_in

CACHE = {"size_bits": 32768}
ROM_PORTS = (
    "i_imem_data => rom_data",
    "o_imem_addr2 => rom_addr2",
    "o_imem_rden2 => rom_rden2",
    "i_imem_data2 => rom_data2",
    "direct_store_inst : entity work.flash",
    "flash_loader_inst : entity work.flash_loader",
    "soc_rst <= rst_sr(1) or flash_halt;",
)
RAM_PORTS = (
    "o_dmem_en => data_en",
    "o_dmem_wren => data_wren",
    "o_dmem_addr => data_addr",
    "i_dmem_rdata => data_rdata",
    "core_ram_inst : entity work.ram",
)


def _segment(side: str, inside: bool) -> dict[str, Any]:
    """Escreve o segmento de um lado, dentro do núcleo ou no bus."""
    base = 0x1000 if side == "instructions" else 0x40000000
    segment: dict[str, Any] = {
        "type": "onchip" if inside else "emulated",
        "base": base,
        "size": "60K" if side == "instructions" else "64K",
        "on_bus": not inside,
    }
    if not inside:
        segment["cache"] = CACHE
    return segment


def _top(tmp_path: Path, rom_inside: bool, ram_inside: bool) -> str:
    """Gera o topo e junta os brancos."""
    platform = yaml.safe_load(platform_file("de0-cv").read_text("utf-8"))
    platform["memory"]["instructions"] = [_segment("instructions", rom_inside)]
    platform["memory"]["data"] = [_segment("data", ram_inside)]
    platform["reserved"] = {
        "tohost": {"base": 0x4000FFE8, "size": 8},
        "fromhost": {"base": 0x4000FFF0, "size": 8},
    }
    platform.pop("flash", None)
    platform["peripherals"].pop("FLASH_CTRL", None)
    sources: list[dict[str, Any]] = platform["interrupts"]["sources"]
    platform["interrupts"]["sources"] = [
        s for s in sources if s["name"] != "INSTR"
    ]
    return top_of(tmp_path, platform)[0]


@pytest.mark.parametrize(
    ("rom_inside", "ram_inside"),
    [(True, True), (True, False), (False, True)],
)
def test_the_memories_inside_the_core_are_wired(
    tmp_path: Path, rom_inside: bool, ram_inside: bool
) -> None:
    """Cada lado dentro do núcleo tem o seu bloco e as suas portas."""
    top = _top(tmp_path, rom_inside, ram_inside)
    for inside, texts in ((rom_inside, ROM_PORTS), (ram_inside, RAM_PORTS)):
        for text in texts:
            if inside:
                check_in(text, top)
            elif text.startswith(("i_ram", "o_ram", "core_ram")):
                check_not_in(text, top)
    if not rom_inside:
        check_not_in("direct_store_inst", top)


def test_the_bus_alone_has_no_core_memory(tmp_path: Path) -> None:
    """Com os dois lados no barramento nada muda no topo."""
    top = _top(tmp_path, False, False)
    check_not_in("direct_store_inst", top)
    check_not_in("core_ram_inst", top)
