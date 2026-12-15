"""Testes da RAM interna do núcleo em LUT ou MLAB (`storage`)."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import BOARDS, CHIPS, platform_file, top_of
from several_support import generate_project, without_flash
from support import check_equal, check_in, check_not_in

from riscv_tools import board_check, fit_estimate
from riscv_tools.board_generate.project import targets_of
from riscv_tools.board_schema import Catalog
from riscv_tools.board_schema.platform_fields import read_platform_file
from riscv_tools.memory_map import load_platform
from riscv_tools.memory_map.storage import LutMemory, lut_memories

KIB = 1024
CACHE = {"size_bits": 32768}
RESERVED = {
    "tohost": {"base": 0x4000FFE8, "size": 8},
    "fromhost": {"base": 0x4000FFF0, "size": 8},
}


def _inside(side: str, **extra: Any) -> dict[str, Any]:
    """Escreve uma memória dentro do núcleo."""
    base = 0x1000 if side == "instructions" else 0x40000000
    size = "60K" if side == "instructions" else "64K"
    return {
        "type": "onchip",
        "base": base,
        "size": size,
        "on_bus": False,
        **extra,
    }


def _bus(**extra: Any) -> dict[str, Any]:
    """Escreve uma memória emulada no barramento."""
    return {"type": "emulated", "on_bus": True, **extra}


def _platform(
    board: str,
    instructions: list[dict[str, Any]],
    data: list[dict[str, Any]],
    boot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Monta a plataforma de placa com as memórias dadas."""
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    platform["memory"]["instructions"] = instructions
    platform["memory"]["data"] = data
    if boot is not None:
        platform["memory"]["boot"] |= boot
    platform["reserved"] = RESERVED
    without_flash(platform)
    return platform


def _written(tmp_path: Path, platform: dict[str, Any]) -> Path:
    """Grava a plataforma."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return path


def _top(tmp_path: Path, platform: dict[str, Any]) -> str:
    """Gera o topo da plataforma, com os brancos juntados."""
    return top_of(tmp_path, platform)[0]


def _findings(path: Path) -> str:
    """Junta as mensagens do validador e do cabimento."""
    found = board_check.check_platform(
        read_platform_file(path), path.parent, catalog=Catalog(BOARDS, CHIPS)
    )
    return " | ".join(str(item) for item in found)


def test_the_instructions_inside_the_core_can_be_in_logic(
    tmp_path: Path,
) -> None:
    """O bloco direto vira a `lut_flash`, com as mesmas ligações."""
    platform = _platform(
        "de0-cv",
        [_inside("instructions", storage="lut")],
        [_inside("data")],
    )
    top = _top(tmp_path, platform)
    check_in("direct_store_inst : entity work.lut_flash", top)
    check_in('ram_style => "MLAB, no_rw_check"', top)
    check_in("i_clk_a => clk_fetch", top)
    check_not_in("direct_store_inst : entity work.flash ", top)
    check_in("flash_loader_inst : entity work.flash_loader", top)
    check_in("core_ram_inst : entity work.ram", top)


def test_the_data_inside_the_core_can_be_in_logic(tmp_path: Path) -> None:
    """A RAM direta vira a `lut_ram` de uma porta com byte."""
    platform = _platform(
        "de0-cv",
        [_inside("instructions")],
        [_inside("data", storage="lut")],
    )
    top = _top(tmp_path, platform)
    check_in("core_ram_inst : entity work.lut_ram", top)
    check_in('operation_mode => "SINGLE_PORT"', top)
    check_in("byte_lanes => 4", top)
    check_not_in("core_ram_inst : entity work.ram ", top)
    check_in("direct_store_inst : entity work.flash ", top)


def test_the_first_of_several_inside_the_core_can_be_in_logic(
    tmp_path: Path,
) -> None:
    """A primeira de várias, dentro do núcleo, também troca o bloco."""
    platform = _platform(
        "de0-cv",
        [
            _inside("instructions", size="32K", storage="lut"),
            _bus(size="64K", cache=CACHE),
        ],
        [_bus(base=0x40000000, size="64K", cache=CACHE)],
    )
    top = _top(tmp_path, platform)
    check_in("direct_store_inst : entity work.lut_flash", top)
    check_in("em0_halt", top)
    check_not_in("direct_store_inst : entity work.flash ", top)


def test_an_onchip_among_several_data_memories_can_be_in_logic(
    tmp_path: Path,
) -> None:
    """A `onchip` entre várias de dados usa a `lut_ram`."""
    platform = _platform(
        "de0-cv",
        [_inside("instructions")],
        [
            _bus(base=0x40000000, size="64K", cache=CACHE),
            _inside("data", base=0x40010000, size="8K", storage="lut"),
        ],
    )
    top = _top(tmp_path, platform)
    check_in("dm1_store_inst : entity work.lut_ram", top)
    check_in('operation_mode => "SINGLE_PORT"', top)


def test_the_boot_memory_can_be_in_logic(tmp_path: Path) -> None:
    """A BOOT_MEMORY em lógica é uma ROM com o conteúdo do bitstream."""
    platform = _platform(
        "de0-cv",
        [_inside("instructions")],
        [_inside("data")],
        boot={"storage": "lut"},
    )
    top = _top(tmp_path, platform)
    check_in("boot_inst : entity work.lut_ram", top)
    check_in('operation_mode => "ROM"', top)
    check_in('init_file => "./boot_memory_init.mif"', top)
    check_not_in("entity work.boot_memory", top)


def test_the_blocks_are_what_omitting_storage_gives(tmp_path: Path) -> None:
    """`storage: block` escrito gera o mesmo que omitido."""
    plain = _platform("de0-cv", [_inside("instructions")], [_inside("data")])
    spelled = _platform(
        "de0-cv",
        [_inside("instructions", storage="block")],
        [_inside("data", storage="block")],
        boot={"storage": "block"},
    )
    first = generate_project(_written(tmp_path / "a", plain)).files
    second = generate_project(_written(tmp_path / "b", spelled)).files
    check_equal(second, first)
    for gone in ("lut_ram", "lut_flash"):
        check_not_in(gone, " ".join(first.values()))


def test_what_is_in_logic_is_listed_and_loads_the_components(
    tmp_path: Path,
) -> None:
    """Cada memória em lógica tem o seu uso e o seu componente."""
    platform = _platform(
        "de0-cv",
        [_inside("instructions", storage="lut")],
        [_inside("data", storage="lut")],
        boot={"storage": "lut"},
    )
    path = _written(tmp_path, platform)
    loaded = load_platform(path)
    check_equal(
        lut_memories(loaded),
        [
            LutMemory("instr", 4 * KIB),
            LutMemory("loaded", 64 * KIB),
            LutMemory("data", 64 * KIB),
        ],
    )
    check_equal(
        targets_of(path, ("soc",)),
        ["soc", "Memory/lut_ram", "Memory/lut_flash"],
    )


def test_a_board_without_mlab_builds_two_roms_and_registers(
    tmp_path: Path,
) -> None:
    """Sem MLAB o estilo é `logic` e a instrução são duas ROMs."""
    platform = _platform(
        "de2-115",
        [_inside("instructions", size="4K", storage="lut")],
        [_inside("data", size="4K", storage="lut")],
    )
    platform["reserved"] = {
        "tohost": {"base": 0x40000FE8, "size": 8},
        "fromhost": {"base": 0x40000FF0, "size": 8},
    }
    (tmp_path / "a").mkdir()
    top = _top(tmp_path / "a", platform)
    check_in("entity work.lut_flash", top)
    check_in('ram_style => "logic"', top)
    found = _findings(_written(tmp_path / "b", platform))
    check_in("has no MLAB: it is two ROMs", found)
    check_in("memory.data storage lut cannot be reached", found)
    check_not_in("E memory", found)


def test_more_logic_than_the_board_has_is_refused_by_the_fit(
    tmp_path: Path,
) -> None:
    """O limite físico continua sendo o cabimento."""
    platform = _platform(
        "de0-cv",
        [_inside("instructions", storage="lut")],
        [_inside("data", storage="lut")],
    )
    found = _findings(_written(tmp_path, platform))
    check_in("MLAB blocks above", found)


def test_no_block_is_counted_for_a_memory_in_logic() -> None:
    """A BOOT_MEMORY em lógica custa lógica e nenhum bloco."""
    capacity = fit_estimate.Capacity("alm", 18480, 308, 10240, 66, 4, None)
    spec = fit_estimate.ProfileSpec(
        memories=fit_estimate.MemorySpec(
            lut_memories=(LutMemory("instr", 4 * KIB),)
        )
    )
    result = fit_estimate.estimate(
        spec, fit_estimate.empty_table("fam", "alm"), capacity, "x"
    )
    check_equal(result.blocks, 0)


def test_a_wrong_storage_is_refused(tmp_path: Path) -> None:
    """`storage` vale em `emulated` e `onchip`, com dois valores."""
    for data, message in (
        (_inside("data", storage="flop"), "must be one of"),
        (
            {
                "type": "sdram",
                "base": 0x40000000,
                "size": "4K",
                "on_bus": True,
                "storage": "lut",
            },
            "only valid with type",
        ),
    ):
        platform = _platform("de0-cv", [_inside("instructions")], [data])
        path = _written(tmp_path, platform)
        with pytest.raises(ValueError, match=message):
            load_platform(path)


def test_a_wrong_boot_storage_is_refused(tmp_path: Path) -> None:
    """A BOOT_MEMORY aceita `block` e `lut`."""
    platform = _platform(
        "de0-cv",
        [_inside("instructions")],
        [_inside("data")],
        boot={"storage": "flop"},
    )
    path = _written(tmp_path, platform)
    with pytest.raises(ValueError, match=r"memory\.boot\.storage"):
        load_platform(path)
