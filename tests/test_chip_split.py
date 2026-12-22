"""Testes de `offset`, da divisão de um chip e de `on_bus`."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import check, check_equal, check_in, check_not_in

from riscv_tools.board_schema import SchemaError, parse_platform_fields
from riscv_tools.memory_choice import chip_split
from riscv_tools.memory_map import load_platform
from riscv_tools.memory_map.platform_h import render_platform_h
from riscv_tools.memory_map.problems import platform_problems
from riscv_tools.sdram_windows import (
    WindowError,
    window_named,
    windows_from_config,
    windows_from_platform,
)

MIB = 1 << 20
INSTR_BASE = 0x1000
DATA_BASE = 0x40000000


def _segment(kind: str, base: int, size: int, **extra: Any) -> dict[str, Any]:
    """Monta um segmento no barramento."""
    on_bus = kind != "onchip"
    return {
        "type": kind,
        "base": base,
        "size": size,
        "on_bus": on_bus,
        **extra,
    }


def split(flash_mib: int, ram_mib: int, **extra: Any) -> dict[str, Any]:
    """Monta um bloco de memória que divide um chip em dois."""
    flash = flash_mib * MIB - INSTR_BASE
    return {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [
            _segment("sdram", INSTR_BASE, flash, offset=INSTR_BASE)
        ],
        "data": [
            _segment(
                "sdram",
                DATA_BASE,
                ram_mib * MIB,
                offset=flash_mib * MIB,
                **extra,
            )
        ],
    }


def load(root: Path, memory: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Grava uma plataforma com o bloco de memória e a carrega."""
    data = {"memory": memory, **changes}
    path = root / "platform.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return load_platform(path)


@pytest.mark.parametrize(
    ("sizes", "bits", "ram_high", "aligned"),
    [
        ((32, 32), (25, 25), 1, True),
        ((48, 16), (26, 24), 3, True),
        ((16, 48), (24, 26), 0, False),
    ],
)
def test_the_split_is_what_the_platform_writes(
    tmp_path: Path,
    sizes: tuple[int, int],
    bits: tuple[int, int],
    ram_high: int,
    aligned: bool,
) -> None:
    """As divisões de 32/32, 48/16 e 16/48 MiB, sem nada fixado."""
    flash, ram = sizes
    flash_bits, ram_bits = bits
    platform = load(tmp_path, split(flash, ram))
    check_equal(chip_split.problems(platform), [])
    found = chip_split.windows(platform)
    check_equal(found["INSTR"].low_bits, flash_bits)
    check_equal(found["INSTR"].offset, INSTR_BASE)
    check_equal(found["INSTR"].aligned, True)
    check_equal(found["INSTR"].fixed_high, 0)
    check_equal(found["DATA"].low_bits, ram_bits)
    check_equal(found["DATA"].offset, flash * MIB)
    check_equal(found["DATA"].aligned, aligned)
    check_equal(found["DATA"].fixed_high, ram_high if aligned else 0)
    check_equal(found["DATA"].end, (flash + ram) * MIB)


def test_the_window_table_of_the_host_follows_the_split(
    tmp_path: Path,
) -> None:
    """A palavra do chip de um endereço é o offset mais a distância."""
    table = windows_from_platform(load(tmp_path, split(16, 48)))
    ram = window_named(table, "data")
    check_equal(ram.word_address(DATA_BASE), 16 * MIB // 4)
    check_equal(ram.word_address(DATA_BASE + 8), 16 * MIB // 4 + 2)
    flash = window_named(table, "INSTR")
    check_equal(flash.word_address(INSTR_BASE), INSTR_BASE // 4)
    with pytest.raises(WindowError, match="outside"):
        flash.word_address(DATA_BASE)
    with pytest.raises(WindowError, match="word aligned"):
        flash.word_address(INSTR_BASE + 2)


def test_a_region_without_offset_keeps_the_address_of_the_soc(
    tmp_path: Path,
) -> None:
    """Só a RAM na SDRAM não gera janela e mantém a identidade."""
    memory = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment("emulated", INSTR_BASE, 252 * 1024)],
        "data": [_segment("sdram", DATA_BASE, 64 * MIB)],
    }
    platform = load(tmp_path, memory)
    check_equal(chip_split.windows(platform), {})
    check_equal(windows_from_platform(platform)["DATA"].offset, 0)
    check_not_in(
        "CHIP_OFFSET", render_platform_h(platform, _table(), "p.yaml")
    )


def _table() -> dict[str, int]:
    """Fornece os símbolos que o header da plataforma lê."""
    return {"DATA.base": DATA_BASE, "DATA.end": DATA_BASE + 1, "INSTR.size": 1}


def test_the_header_of_the_platform_carries_the_split(
    tmp_path: Path,
) -> None:
    """O host e os programas leem a janela do header."""
    platform = load(tmp_path, split(32, 32))
    table = _table() | {"INSTR.size": 32 * MIB - INSTR_BASE}
    text = render_platform_h(platform, table, "p.yaml")
    check_in("#define RV_INSTR_CHIP_OFFSET 0x00001000", text)
    check_in("#define RV_DATA_CHIP_OFFSET 0x02000000", text)
    check_in("#define RV_DATA_CHIP_LOW_BITS 0x00000019", text)
    check_in("#define RV_DATA_CHIP_HIGH 0x00000001", text)
    check_in("#define RV_INSTR_WINDOW_KIB 0x00007FFC", text)


def test_the_window_table_of_the_config_repeats_the_platform() -> None:
    """`memory.sdram_windows` e a RAM legada da configuração."""
    cfg = {
        "memory": {
            "sdram_windows": {
                "INSTR": {"base": 0x1000, "size": "31M", "offset": 0x1000},
                "DATA": {"base": 0x40000000, "size": "32M", "offset": "32M"},
            }
        }
    }
    table = windows_from_config(cfg)
    check_equal(table["DATA"].offset, 32 * MIB)
    check_equal(table["INSTR"].size, 31 * MIB)
    legacy = windows_from_config(
        {"memory": {"data_base": DATA_BASE, "data_words": 1024}}
    )
    check_equal(legacy["DATA"].size, 4096)
    check_equal(windows_from_config({}), {})
    with pytest.raises(WindowError, match="not in the sdram"):
        window_named(legacy, "INSTR")


def test_two_regions_in_one_chip_must_not_overlap(tmp_path: Path) -> None:
    """São verificadas as faixas do chip, não os endereços do SoC."""
    memory = split(32, 32)
    memory["data"][0]["offset"] = 16 * MIB
    found = chip_split.problems(load(tmp_path, memory))
    check_in("overlaps", str(found[0]))


def test_two_regions_in_one_chip_both_need_an_offset(tmp_path: Path) -> None:
    """A divisão é explícita, e um só offset é recusado."""
    memory = split(32, 32)
    del memory["data"][0]["offset"]
    found = chip_split.problems(load(tmp_path, memory))
    check_in("share the sdram chip", str(found[0]))


@pytest.mark.parametrize(
    ("kind", "offset", "message"),
    [
        ("emulated", 0x1000, "only valid with type sdram"),
        ("sdram", 0x1001, "multiples of 4096"),
        ("sdram", -4096, "multiples of 4096"),
    ],
)
def test_an_offset_is_checked(
    tmp_path: Path, kind: str, offset: int, message: str
) -> None:
    """Só a SDRAM o tem, e ele é um número inteiro de páginas."""
    memory = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment("emulated", INSTR_BASE, 252 * 1024)],
        "data": [_segment(kind, DATA_BASE, 64 * MIB, offset=offset)],
    }
    found = chip_split.problems(load(tmp_path, memory))
    check_in(message, " ".join(str(f) for f in found))


def test_the_flash_controller_needs_a_flash_the_core_can_program(
    tmp_path: Path,
) -> None:
    """Uma FLASH na SDRAM não tem FLASH_CTRL nem a linha 6 do PLIC."""
    peripherals = {"FLASH_CTRL": {"base": 0xB0000000, "size": 16}}
    platform = load(tmp_path, split(32, 32), peripherals=peripherals)
    found = [str(p) for p in platform_problems(platform)]
    refused = "FLASH_CTRL needs an instruction memory"
    check(any(refused in line for line in found))
    clean = load(tmp_path, split(32, 32))
    check(
        not any("FLASH_CTRL" in str(p) for p in platform_problems(clean)),
        "without FLASH_CTRL the platform is accepted",
    )


@pytest.mark.parametrize("kind", ["onchip", "emulated", "sdram", "sram"])
def test_the_data_memory_takes_every_type_but_flash(
    tmp_path: Path, kind: str
) -> None:
    """`onchip`, `emulated`, `sdram` e `sram` são memórias de dados."""
    memory = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment("onchip", INSTR_BASE, 4096)],
        "data": [_segment(kind, DATA_BASE, 4096)],
    }
    platform = load(tmp_path, memory)
    check_equal(platform["regions"][2]["base"], DATA_BASE)


def test_the_data_memory_refuses_flash(tmp_path: Path) -> None:
    """A CPU não escreve em uma flash por um acesso comum."""
    memory = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment("onchip", INSTR_BASE, 4096)],
        "data": [_segment("flash", DATA_BASE, 4096)],
    }
    with pytest.raises(ValueError, match=r"memory\.data\.type flash is not"):
        load(tmp_path, memory)


@pytest.mark.parametrize(
    "kind", ["onchip", "emulated", "flash", "sram", "sdram"]
)
def test_the_instruction_memory_takes_the_five_types(
    tmp_path: Path, kind: str
) -> None:
    """`instructions` é toda memória da qual o núcleo pode buscar."""
    memory = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment(kind, INSTR_BASE, 4096)],
        "data": [_segment("onchip", DATA_BASE, 4096)],
    }
    check_in("regions", load(tmp_path, memory))


def test_on_bus_false_is_the_port_of_the_core(tmp_path: Path) -> None:
    """Fora do núcleo, a memória é lida pelo barramento."""
    memory: dict[str, Any] = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment("sdram", INSTR_BASE, 4096)],
        "data": [_segment("sdram", DATA_BASE, 4096)],
    }
    memory["instructions"][0]["on_bus"] = False
    with pytest.raises(ValueError, match="needs on_bus: true"):
        load(tmp_path, memory)
    onchip = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment("onchip", INSTR_BASE, 4096)],
        "data": [_segment("onchip", DATA_BASE, 4096)],
    }
    platform = load(tmp_path, onchip)
    check_equal(platform["memory"]["instr"], {"external": False})
    check_equal(platform["memory"]["data"], {"external": False})


def test_on_bus_true_over_onchip_is_refused_by_the_board_fields(
    tmp_path: Path,
) -> None:
    """A plataforma de placa precisa nomear o que há no barramento."""
    memory: dict[str, Any] = {
        "boot": {"base": 0, "size": "4K"},
        "instructions": [_segment("onchip", INSTR_BASE, 4096)],
        "data": [_segment("onchip", DATA_BASE, 4096)],
    }
    memory["data"][0]["on_bus"] = True
    platform = load(
        tmp_path,
        memory,
        clocks={"core": {"mhz": 50}},
        board="auto",
        boards=["de0-cv"],
        platform="x",
    )
    with pytest.raises(SchemaError, match="backend is required"):
        parse_platform_fields(platform)


def test_fetch_belongs_to_the_data_in_the_sdram(tmp_path: Path) -> None:
    """A porta de instruções alcança a RAM se a plataforma disser."""
    memory = split(32, 32, fetch=True)
    platform = load(tmp_path, memory)
    check_equal(platform["memory"]["data"]["fetch"], True)
    wrong = split(32, 32)
    wrong["instructions"][0]["fetch"] = True
    with pytest.raises(ValueError, match="only belongs to the data"):
        load(tmp_path, wrong)
