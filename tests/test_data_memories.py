"""Testes de várias memórias de dados numa plataforma."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from several_support import (
    check_board_finds,
    check_refused,
    generate_project,
    map_problems,
    top_of,
    write_platform,
)
from support import check_equal, check_in, check_not_in

from riscv_tools import memory_map, ram_target
from riscv_tools.board_inputs import InputError
from riscv_tools.memory_map import (
    chip_split,
    config_from_platform,
    load_platform,
    validate_platform,
)
from riscv_tools.memory_map.memory import cache_window_bits
from riscv_tools.memory_map.parts import data_parts, part_devices
from riscv_tools.sdram_windows import windows_from_platform

KIB = 1024
MIB = 1024 * KIB
RAM = 0x40000000
CACHE = {"size_bits": 32768}


def _segment(kind: str, size: str, **extra: Any) -> dict[str, Any]:
    """Escreve um segmento no barramento."""
    return {"type": kind, "size": size, "on_bus": True, **extra}


def _first(kind: str, size: str = "64K", **extra: Any) -> dict[str, Any]:
    """Escreve o primeiro segmento de dados, com a base e a cache."""
    return _segment(kind, size, base=RAM, cache=CACHE, **extra)


def _write(
    tmp_path: Path,
    data: list[dict[str, Any]],
    board: str = "de2-115",
    end: int | None = None,
    **changes: Any,
) -> Path:
    """Grava uma plataforma de placa com as memórias de dados dadas."""
    if end is None:
        sizes = [memory_map.evaluate(item["size"]) for item in data]
        end = RAM + sum(sizes)
    memory = {
        "instructions": [
            _segment("emulated", "64K", base=0x1000, cache=CACHE)
        ],
        "data": data,
    }
    fixed: dict[str, Any] = {
        "reserved": {
            "tohost": {"base": end - 0x18, "size": 8},
            "fromhost": {"base": end - 0x10, "size": 8},
        },
        "clocks": {
            "core": {"mhz": 50, "phase_ps": 8250},
            "fetch": {"mhz": 50, "phase_ps": 0},
            "mem": {"mhz": 100},
        },
    }
    return write_platform(tmp_path, memory, board, fixed | changes)


def _top(path: Path) -> str:
    """Gera o projeto e dá o topo."""
    return top_of(generate_project(path))


def _sharing(path: Path) -> str:
    """Junta os problemas dos deslocamentos no chip."""
    return " | ".join(str(p) for p in chip_split.problems(load_platform(path)))


def _missing(text: str, expected: tuple[str, ...]) -> list[str]:
    """Lista os trechos que o texto não tem."""
    return [item for item in expected if item not in text]


def test_the_bases_left_out_follow_one_another(tmp_path: Path) -> None:
    """A primeira declara a base e as demais vêm em seguida."""
    data = [_first("sdram", "128M"), _segment("sram", "2M")]
    path = _write(tmp_path, data)
    platform = load_platform(path)
    check_equal(
        [(p.base, p.size) for p in data_parts(platform)],
        [(RAM, 128 * MIB), (RAM + 128 * MIB, 2 * MIB)],
    )
    ram = platform["regions"][2]
    check_equal((ram["base"], ram["size"]), (RAM, 130 * MIB))
    # 130 MiB não é potência de dois: a janela é a de 256 MiB.
    check_equal(cache_window_bits(platform), 28)
    check_equal(map_problems(path), "")
    check_equal(part_devices(platform), ["sram"])


def test_the_first_data_memory_needs_its_base(tmp_path: Path) -> None:
    """Sem a primeira base não há de onde calcular."""
    data = [_segment("emulated", "64K"), _segment("emulated", "64K")]
    path = _write(tmp_path, data, end=RAM + 128 * KIB)
    with pytest.raises(ValueError, match="base is required"):
        load_platform(path)


@pytest.mark.parametrize(
    ("second", "message"),
    [
        (_segment("onchip", "64K"), "cannot share the side"),
        (_segment("emulated", "64K", cache=CACHE), "one data cache"),
        (_segment("emulated", "64K", fetch=True), "has fetch"),
        (_segment("emulated", "64K", sector_bytes=4096), "sector_bytes"),
        (_segment("emulated", "6K"), "multiple of 4096"),
        (_segment("sram", "64K", offset=0), "only valid with"),
        (_segment("sram", "64K", latency={"first": 2}), "only valid with"),
        ({"type": "emulated", "size": "64K"}, "on_bus: true"),
        (_segment("emulated", "64K", base=0x50000000), "must be 0x40010000"),
    ],
)
def test_a_second_memory_outside_the_limits_is_refused(
    tmp_path: Path, second: dict[str, Any], message: str
) -> None:
    """Cada limite diz o que falta."""
    path = _write(tmp_path, [_first("emulated"), second], end=RAM + 8 * KIB)
    check_refused(path, message)


@pytest.mark.parametrize("kind", ["sdram", "sram"])
def test_a_chip_appears_once(tmp_path: Path, kind: str) -> None:
    """A placa tem um chip de cada."""
    path = _write(tmp_path, [_first(kind), _segment(kind, "64K")])
    check_refused(path, f"two segments of type {kind}")


def test_the_host_words_stay_in_the_last_memory(tmp_path: Path) -> None:
    """`tohost` e `fromhost` na primeira memória são recusados."""
    data = [_first("emulated"), _segment("emulated", "64K")]
    path = _write(tmp_path, data, end=RAM + 64 * KIB)
    found = map_problems(path)
    check_in("reserved.tohost is not in the last data memory", found)


def test_an_asic_has_one_data_memory(tmp_path: Path) -> None:
    """O topo ASIC não tem o decodificador."""
    data = [_first("emulated"), _segment("emulated", "64K")]
    path = _write(tmp_path, data, target="asic")
    check_in("an ASIC platform has one data memory", map_problems(path))


def test_the_ram_stays_on_the_bus(tmp_path: Path) -> None:
    """`--memory ram=int` não cabe com várias memórias."""
    data = [_first("emulated"), _segment("emulated", "64K")]
    platform = load_platform(_write(tmp_path, data))
    try:
        memory_map.set_memory_override("ram=int,dcache=off")
        found = " ".join(str(p) for p in validate_platform(platform))
    finally:
        memory_map.set_memory_override(None)
    check_in("need the RAM on the bus", found)


def test_one_port_memories_get_decoders_and_arbiters(
    tmp_path: Path,
) -> None:
    """SRAM e emulada: dois decodificadores e um árbitro por chip."""
    data = [_first("sram", fetch=True), _segment("emulated", "32K")]
    top = _top(_write(tmp_path, data))
    expected = (
        "entity work.mem_range_decoder generic map ( slaves => 2, "
        "window_bits => 26, base_kib => 0, size_kib => (64, 32), "
        "late_rdata => (true, true), late_outside => true",
        "ram_fetch_range_inst",
        "o_s_wren => open",
        "dm1_addr <= std_logic_vector(unsigned(rsd_addr) - unsigned'(x\""
        '40010000"));',
        "dm0_arbiter_inst : entity work.ram_port_arbiter",
        "dm1_arbiter_inst : entity work.ram_port_arbiter",
        "i_b_rden => rsi_rden(1)",
        "size_bytes => work.chip_",
        "base_kib => 0",
        "i_addr => cm0_addr",
        "size_bytes => 32768, base_kib => 0, latency => 0",
        "o_ramd_addr => rd_addr",
        "o_rami_addr => ri_addr",
    )
    check_equal(_missing(top, expected), [])
    check_not_in("RAM_BASE_KIB mod 65536", top)
    check_not_in("ri_ready <= '0';", top)


def test_without_fetch_the_instruction_port_is_idle(tmp_path: Path) -> None:
    """Sem `fetch` há um decodificador e o árbitro atende só dados."""
    data = [_first("emulated"), _segment("emulated", "64K")]
    top = _top(_write(tmp_path, data, "de0-cv"))
    check_not_in("ram_fetch_range_inst", top)
    check_in("i_b_rden => '0'", top)
    check_in("ri_ready <= '0';", top)
    check_in("size_bytes => 65536, base_kib => 0", top)


def test_the_sdram_takes_both_bridges(tmp_path: Path) -> None:
    """A SDRAM liga-se direto aos decodificadores, sem outro árbitro."""
    data = [_first("emulated", fetch=True), _segment("sdram", "64K")]
    path = _write(tmp_path, data, "de0-cv")
    top = _top(path)
    expected = (
        "sdd_addr <= std_logic_vector(unsigned(rsd_addr) - unsigned'(x\""
        '40010000"));',
        "sdd_addr_c <= sdd_addr;",
        "i_rden => sdd_rden, i_wren => sdd_wren",
        "rsi_ready(1) <= sdi_ready;",
        "ins_rden <= sdi_rden;",
    )
    check_equal(_missing(top, expected), [])
    check_equal(top.count("entity work.sdram_ctrl"), 1)
    check_equal(top.count("entity work.ram_port_arbiter"), 1)
    window = windows_from_platform(load_platform(path))["RAM"]
    check_equal(
        (window.base, window.size, window.offset),
        (RAM + 64 * KIB, 64 * KIB, 0),
    )


def test_the_chip_offset_of_the_sdram_is_added(tmp_path: Path) -> None:
    """Com `offset` o byte do chip é o dele mais a posição na faixa."""
    data = [
        _first("sdram", offset="1M"),
        _segment("emulated", "64K"),
    ]
    top = _top(_write(tmp_path, data, "de0-cv"))
    check_in(
        "sdd_addr <= std_logic_vector(unsigned(rsd_addr) - unsigned'(x\""
        '3FF00000"));',
        top,
    )


def test_a_chip_shared_with_the_instructions_needs_offsets(
    tmp_path: Path,
) -> None:
    """Instruções e dados na SDRAM declaram o `offset` no mesmo chip."""
    code = [_segment("sdram", "64K", base=0x1000, cache=CACHE)]
    data = [_first("emulated"), _segment("sdram", "64K")]
    path = _write(tmp_path, data)
    platform = yaml.safe_load(path.read_text("utf-8"))
    platform["memory"]["instructions"] = code
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    check_in("needs an offset", _sharing(path))
    code[0]["offset"] = 0
    data[1]["offset"] = "1M"
    platform["memory"]["instructions"] = code
    platform["memory"]["data"] = data
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    check_equal(_sharing(path), "")
    top = _top(path)
    check_equal(top.count("entity work.sdram_ctrl"), 1)
    check_in("rsd_ready(1) <= sdd_ready;", top)
    check_in("ins_addr <= fl_addr_c;", top)


def test_a_data_memory_bigger_than_its_chip_is_refused(
    tmp_path: Path,
) -> None:
    """A capacidade é conferida memória por memória."""
    data = [_first("emulated"), _segment("sram", "4M")]
    path = _write(tmp_path, data)
    check_board_finds(path, tmp_path, "region RAM1 4")


def test_the_host_does_not_reach_several_data_memories(
    tmp_path: Path,
) -> None:
    """O acesso pela JTAG é recusado em vez de ler a palavra errada."""
    data = [_first("emulated"), _segment("emulated", "64K")]
    path = _write(tmp_path, data, config={"rom": "FLASH", "ram": "RAM"})
    cfg = config_from_platform(path)
    cfg["quartus"] = dict[str, Any]()
    with pytest.raises(ValueError, match="several data memories"):
        ram_target.target_from_config(cfg)


def _in_sram(
    tmp_path: Path, data: str = "emulated", cached: bool = True
) -> Path:
    """Uma plataforma com as instruções na SRAM."""
    path = _write(tmp_path, [_first(data)])
    platform = yaml.safe_load(path.read_text("utf-8"))
    code = _segment("sram", "64K", base=0x1000)
    if cached:
        code["cache"] = CACHE
    platform["memory"]["instructions"] = [code]
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return path


def test_the_instructions_in_the_sram_get_the_controller(
    tmp_path: Path,
) -> None:
    """O controlador só lê, e o aviso diz que nada grava a SRAM."""
    result = generate_project(_in_sram(tmp_path))
    expected = (
        "o_flash_addr => fl_addr",
        "sram_rom_inst : entity work.sram_ctrl",
        "i_rden => fl_rden, i_wren => '0'",
        "fl_busy <= fl_rden and not fl_ready;",
    )
    check_equal(_missing(top_of(result), expected), [])
    check_in("no tool or loader writes it", " ".join(result.warnings))


@pytest.mark.parametrize(
    ("data", "cached", "message"),
    [
        ("emulated", False, "needs the instruction cache"),
        ("sram", True, "cannot share the sram"),
    ],
)
def test_the_instructions_in_the_sram_have_limits(
    tmp_path: Path, data: str, cached: bool, message: str
) -> None:
    """Sem cache ou com os dados no chip, a geração recusa."""
    path = _in_sram(tmp_path, data, cached)
    with pytest.raises(InputError, match=message):
        generate_project(path)
