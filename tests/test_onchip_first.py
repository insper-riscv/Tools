"""A primeira memória de instruções no núcleo, as outras no bus."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import platform_file, top_of
from support import check_equal, check_in, check_not_in

from riscv_tools.config_package.config_pkg import render_variant
from riscv_tools.memory_map import (
    config_from_platform,
    load_platform,
    validate_platform,
)
from riscv_tools.memory_map.generate import render_vhdl
from riscv_tools.memory_map.parts import direct_window, parts
from riscv_tools.memory_map.symbol_table import symbol_table

KIB = 1024
CACHE = {"size_bits": 32768}


def _inside(size: str = "60K", **extra: Any) -> dict[str, Any]:
    """Escreve a primeira memória, dentro do núcleo."""
    return {"type": "onchip", "size": size, "on_bus": False, **extra}


def _bus(kind: str = "emulated", **extra: Any) -> dict[str, Any]:
    """Escreve uma memória no barramento."""
    return {"type": kind, "size": "64K", "on_bus": True, **extra}


def _platform(
    instructions: list[dict[str, Any]], **changes: Any
) -> dict[str, Any]:
    """Monta a plataforma de placa com as memórias dadas."""
    board = changes.pop("board", "de0-cv")
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    platform["memory"]["instructions"] = instructions
    platform["memory"]["data"] = [_bus(base=0x40000000, cache=CACHE)]
    platform["reserved"] = {
        "tohost": {"base": 0x4000FFE8, "size": 8},
        "fromhost": {"base": 0x4000FFF0, "size": 8},
    }
    for key in ("instr_banks", "interrupts", "profiles"):
        platform.pop(key, None)
    peripherals: dict[str, Any] = platform.setdefault("peripherals", {})
    peripherals.pop("FLASH_CTRL", None)
    if changes.pop("flash_ctrl", False):
        peripherals["FLASH_CTRL"] = {"base": 0xB0000000, "size": 16}
    platform["clocks"] = {
        "core": {"mhz": 50, "phase_ps": 8250},
        "fetch": {"mhz": 50, "phase_ps": 0},
    }
    if any(s["type"] in ("sdram", "flash") for s in instructions):
        platform["clocks"]["mem"] = {"mhz": 100}
    platform.update(changes)
    return platform


def _write(tmp_path: Path, platform: dict[str, Any]) -> Path:
    """Grava a plataforma."""
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return path


def test_the_next_memory_starts_at_the_end_of_the_window(
    tmp_path: Path,
) -> None:
    """A janela é a potência de dois que cobre o boot e a primeira."""
    names = {"instr": "INSTR", "data": "DATA"}
    instructions = [_inside("32K"), _bus(cache=CACHE)]
    path = _write(tmp_path, _platform(instructions, config=names))
    platform = load_platform(path)
    check_equal(
        [(p.base, p.size, p.direct) for p in parts(platform)],
        [(0x1000, 32 * KIB, True), (0x10000, 64 * KIB, False)],
    )
    check_equal(direct_window(platform), 64 * KIB)
    flash = platform["regions"][1]
    check_equal((flash["base"], flash["size"]), (0x1000, 124 * KIB))
    check_equal([str(p) for p in validate_platform(platform)], [])
    memory = config_from_platform(path)["memory"]
    check_equal(memory["instr_first_end"], 64 * KIB)


@pytest.mark.parametrize(
    ("instructions", "message"),
    [
        ([_inside(cache=CACHE), _bus()], "declare the cache in segment 1"),
        ([_inside(), _bus(), _bus(cache=CACHE)], "in segment 1"),
        ([_bus(cache=CACHE), _inside()], "only the first memory"),
        ([_inside(), _bus(base=0xF000)], "overlaps"),
        (
            [_inside() | {"on_bus": True}, _bus(cache=CACHE)],
            "write on_bus: false",
        ),
    ],
)
def test_the_limits_of_a_memory_inside_the_core(
    tmp_path: Path, instructions: list[dict[str, Any]], message: str
) -> None:
    """Cada limite diz o que falta."""
    path = _write(tmp_path, _platform(instructions))
    with pytest.raises(ValueError, match=message):
        load_platform(path)


def _packages(tmp_path: Path, platform: dict[str, Any]) -> tuple[str, str]:
    """Escreve o pacote do mapa e o config_pkg, sem brancos a mais."""
    path = _write(tmp_path, platform)
    loaded = load_platform(path)
    spec = loaded["generate"]["vhdl"]
    vhdl = render_vhdl(loaded, spec, symbol_table(loaded), "p", path)
    config = render_variant(loaded, path, path.parent)
    return " ".join(vhdl.split()), " ".join(config.split())


def test_the_config_pkg_has_the_hardware_view(tmp_path: Path) -> None:
    """A BOOT_MEMORY é a janela e a FLASH do barramento começa nela."""
    platform = _platform([_inside(), _bus(cache=CACHE)])
    platform["generate"]["config_pkg"] = {"path": "config_pkg.vhd"}
    vhdl, config = _packages(tmp_path, platform)
    check_in("constant BOOT_MEMORY_BITS : natural := 12;", vhdl)
    check_in("constant DIRECT_MEMORY_SIZE_BYTES : positive := 65536;", vhdl)
    check_in("constant DIRECT_MEMORY_END_KIB : natural := 64;", vhdl)
    check_in("constant BOOT_MEMORY_BITS : natural := 16;", config)
    check_in(
        'INSTR_BASE : map_addr_st := resize(unsigned\'(x"00010000")', config
    )
    check_in("constant MEM_INSTR_ON_BUS : boolean := true;", config)


def test_a_map_without_the_window_has_no_new_constant(
    tmp_path: Path,
) -> None:
    """Quem não pede a memória dentro do núcleo recebe o de sempre."""
    platform = _platform([_bus(cache=CACHE), _bus()])
    path = _write(tmp_path, platform)
    loaded = load_platform(path)
    spec = loaded["generate"]["vhdl"]
    vhdl = render_vhdl(loaded, spec, symbol_table(loaded), "p", path)
    check_not_in("DIRECT", vhdl)


def _top(
    tmp_path: Path, instructions: list[dict[str, Any]], **more: Any
) -> str:
    """Gera o topo, com os brancos juntados."""
    return top_of(tmp_path, _platform(instructions, **more))[0]


def test_the_top_joins_the_boot_and_the_memory_inside(
    tmp_path: Path,
) -> None:
    """Uma BOOT_MEMORY só para o SoC e o decodificador no barramento."""
    top = _top(tmp_path, [_inside(), _bus(cache=CACHE)])
    expected = (
        "boot_memory_size_bytes => DIRECT_MEMORY_SIZE_BYTES",
        "o_imem_addr2 => rom_addr2",
        "i_imem_data2 => rom_data2",
        "o_q => boot_q",
        "boot_data <= direct_data when direct_sel = '1' else boot_q;",
        "direct_store_inst : entity work.flash",
        "slaves => 1, window_bits => 26, base_kib => 64, "
        "size_kib => (0 => 64), late_rdata => (0 => false)",
        "rs_ready(0) <= em1_ready;",
        'init_file => "./init_flash1.mif"',
        "flash_halt <= em0_halt;",
    )
    check_equal([text for text in expected if text not in top], [])
    check_not_in("i_imem_data => ", top)
    check_equal(top.count("entity work.flash_jtag_shell"), 1)


def test_the_nor_first_on_the_bus_takes_the_commands(
    tmp_path: Path,
) -> None:
    """O controlador comanda a NOR depois da memória interna."""
    top = _top(
        tmp_path,
        [_inside(), _bus("flash", cache=CACHE)],
        board="de2-115",
        flash_ctrl=True,
    )
    check_in("i_cmd_valid => fcmd_valid", top)
    check_in("unsigned(fx_addr) - to_unsigned(65536, 32)", top)
    check_not_in("ncmd_", top)
    check_not_in("fcmd_busy <= '0';", top)


def test_the_flash_controller_without_a_chip_answers_idle(
    tmp_path: Path,
) -> None:
    """Sem NOR no barramento as respostas ficam paradas."""
    platform = _platform(
        [_inside(), _bus(cache=CACHE)], board="de2-115", flash_ctrl=True
    )
    top = top_of(tmp_path, platform)[0]
    check_in("fcmd_busy <= '0';", top)
    check_in("signal fcmd_valid, fcmd_busy", top)


@pytest.mark.parametrize(
    ("cache", "early", "late"),
    [
        ({"cache": CACHE}, False, "late_rdata => (0 => true)"),
        ({}, True, "late_rdata => (0 => false)"),
    ],
)
def test_the_sdram_shows_the_word_early_without_a_cache(
    tmp_path: Path, cache: dict[str, Any], early: bool, late: str
) -> None:
    """A busca sem cache toma o dado no ciclo do ready."""
    top = _top(tmp_path, [_inside(), _bus("sdram", **cache)])
    check_in(late, top)
    check_equal("early_rdata => true" in top, early)
