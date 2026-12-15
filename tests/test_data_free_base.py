"""Testes das memórias de dados com a base livre e com buracos."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from several_support import (
    board_changes,
    check_refused,
    generate_project,
    map_problems,
    top_of,
    write_platform,
)
from support import check_equal, check_in, check_not_in
from test_data_memories import CACHE, DATA

from riscv_tools import memory_map
from riscv_tools.app_api import edit
from riscv_tools.memory_map import load_platform
from riscv_tools.memory_map.parts import (
    data_parts,
    host_part,
    loose_parts,
    program_run,
)
from riscv_tools.memory_map.segments import envelope, read_segments
from riscv_tools.ram_target import RamPart, SegmentedRam, spans

KIB = 1024
MIB = 1024 * KIB
# Segunda memória a 64 MiB da primeira: entre as duas há um buraco.
FAR = DATA + 64 * MIB


def _mem(kind: str, size: str, **extra: Any) -> dict[str, Any]:
    """Escreve uma memória de dados no barramento."""
    return {"type": kind, "size": size, "on_bus": True, **extra}


def _head(kind: str, size: str, **extra: Any) -> dict[str, Any]:
    """Escreve a primeira memória de dados, com a base e a cache."""
    return _mem(kind, size, base=DATA, cache=CACHE, **extra)


def _write(tmp_path: Path, data: list[dict[str, Any]], end: int) -> Path:
    """Grava a plataforma DE2-115 com as memórias de dados dadas."""
    memory = {
        "instructions": [_mem("emulated", "64K", base=0x1000, cache=CACHE)],
        "data": data,
    }
    return write_platform(tmp_path, memory, "de2-115", board_changes(end))


def _hole(tmp_path: Path) -> Path:
    """Duas memórias de dados com um buraco entre elas."""
    data = [
        _head("sdram", "64K", fetch=True),
        _mem("sram", "64K", base=FAR),
    ]
    return _write(tmp_path, data, FAR + 64 * KIB)


def _rendered(path: Path, name: str) -> str:
    """Dá o texto do arquivo gerado de nome `name`."""
    platform = yaml.safe_load(path.read_text("utf-8"))
    platform.setdefault("generate", {}).update(
        {
            "specs": {
                "path": "out/ram.specs",
                "instr": "INSTR",
                "data": "DATA",
            },
            "platform_h": {"path": "out/rv32_platform.h"},
        }
    )
    asked = path.with_name("asked.yaml")
    asked.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    text = memory_map.render_all(asked, path.parent)
    return next(t for p, t in text.items() if p.name.endswith(name))


def test_a_base_anywhere_leaves_a_hole(tmp_path: Path) -> None:
    """A base escrita põe a memória onde se quer."""
    path = _hole(tmp_path)
    platform = load_platform(path)
    check_equal(
        [(p.base, p.size) for p in data_parts(platform)],
        [(DATA, 64 * KIB), (FAR, 64 * KIB)],
    )
    ram = platform["regions"][2]
    check_equal((ram["base"], ram["size"]), (DATA, 64 * MIB + 64 * KIB))
    check_equal(map_problems(path), "")


def test_the_order_of_the_list_is_free(tmp_path: Path) -> None:
    """A segunda da lista pode ficar abaixo da primeira."""
    data = [
        _mem("sdram", "64K", base=FAR, cache=CACHE, fetch=True),
        _mem("sram", "64K", base=DATA),
    ]
    path = _write(tmp_path, data, FAR + 64 * KIB)
    platform = load_platform(path)
    ram = platform["regions"][2]
    check_equal((ram["base"], ram["size"]), (DATA, 64 * MIB + 64 * KIB))
    check_equal(map_problems(path), "")
    top = top_of(generate_project(path))
    check_in("bases_kib => (65536, 0)", top)
    # A memória de maior endereço, a primeira da lista, guarda a pilha.
    check_equal(host_part(platform), data_parts(platform)[0])


def test_overlapping_memories_are_refused(tmp_path: Path) -> None:
    """Duas memórias de dados não dividem um byte."""
    data = [
        _head("sdram", "64K"),
        _mem("sram", "64K", base=DATA + 32 * KIB),
    ]
    path = _write(tmp_path, data, DATA + 96 * KIB)
    check_refused(path, r"data\[1\] overlaps memory.data\[0\]")


def test_a_base_must_be_a_multiple_of_a_kib(tmp_path: Path) -> None:
    """O decodificador conta as bases em KiB."""
    data = [_head("sdram", "64K"), _mem("sram", "64K", base=FAR + 4)]
    path = _write(tmp_path, data, FAR + 64 * KIB)
    check_refused(path, "must be a multiple of 1024")


def test_a_host_word_in_the_hole_is_found(tmp_path: Path) -> None:
    """As palavras do hospedeiro ficam na memória de maior endereço."""
    data = [
        _head("sdram", "64K", fetch=True),
        _mem("sram", "64K", base=FAR),
    ]
    path = _write(tmp_path, data, DATA + 64 * KIB)
    check_in("is not in the last data memory", map_problems(path))


def test_a_peripheral_in_the_hole_is_found(tmp_path: Path) -> None:
    """O buraco é parte da região RAM: um periférico nele é recusado."""
    path = _hole(tmp_path)
    platform = yaml.safe_load(path.read_text("utf-8"))
    window = {"base": DATA + 0x2000000, "size": "1K"}
    platform.setdefault("peripherals", {})["GPIO_X"] = window
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    check_in("V-P5 peripheral GPIO_X and DATA overlap", map_problems(path))


def test_the_hole_reaches_the_decoders(tmp_path: Path) -> None:
    """O topo dá a base de cada faixa e a espera do buraco."""
    top = top_of(generate_project(_hole(tmp_path)))
    check_in("bases_kib => (0, 65536), hole_wait => 3,", top)
    check_in("size_kib => (64, 64)", top)
    # Os dois decodificadores, o de dados e o da busca, são soltos.
    check_equal(top.count("hole_wait => 3"), 2)


def test_contiguous_memories_keep_the_old_decoder(tmp_path: Path) -> None:
    """Sem buraco o topo não ganha `bases_kib` nem `hole_wait`."""
    data = [_head("sdram", "64K"), _mem("sram", "64K")]
    path = _write(tmp_path, data, DATA + 128 * KIB)
    top = top_of(generate_project(path))
    check_not_in("bases_kib", top)
    check_not_in("hole_wait", top)
    check_equal(loose_parts(load_platform(path)), [])
    specs = _rendered(path, ".specs")
    check_not_in("__data", specs)
    check_in(f"--defsym=__ram_size={hex(128 * KIB)}", specs)


def test_the_program_links_the_run_with_the_stack(tmp_path: Path) -> None:
    """O linker usa a corrente que termina na memória do topo."""
    path = _hole(tmp_path)
    platform = load_platform(path)
    check_equal(program_run(platform), (FAR, FAR + 64 * KIB))
    check_equal([p.index for p in loose_parts(platform)], [0])
    specs = _rendered(path, ".specs")
    check_in(f"--defsym=__ram={hex(FAR)}", specs)
    check_in(f"--defsym=__ram_size={hex(64 * KIB)}", specs)
    check_in(f"--defsym=__data0={hex(DATA)}", specs)
    check_in(f"--defsym=__data0_size={hex(64 * KIB)}", specs)


def test_the_header_names_the_loose_memories(tmp_path: Path) -> None:
    """O `rv32_platform.h` dá a base e o tamanho da memória solta."""
    path = _hole(tmp_path)
    header = _rendered(path, "rv32_platform.h")
    check_in("#define RV32_DATA0_BASE 0x40000000", header)
    check_in("#define RV32_DATA0_SIZE 0x00010000", header)
    check_not_in("RV32_DATA1", header)


def test_the_first_base_left_out_has_a_default() -> None:
    """Sem `base` a primeira memória de dados vai para `DATA_BASE`."""
    listed = [{"type": "emulated", "size": "64K", "on_bus": True}]
    placed = read_segments(listed, "data", 0x1000, False, 0x20000)
    check_equal(placed[0]["base"], DATA)
    # Se as instruções passam dele, vai para o MiB seguinte.
    placed = read_segments(listed, "data", 0x1000, False, DATA + 1)
    check_equal(placed[0]["base"], DATA + MIB)


def test_a_data_side_without_a_base_and_the_code_is_refused() -> None:
    """Sem as instruções não há de onde calcular a primeira base."""
    listed = [{"type": "emulated", "size": "64K", "on_bus": True}]
    with pytest.raises(ValueError, match=r"memory\.data\.base is required"):
        read_segments(listed, "data")


def test_the_envelope_runs_from_the_lowest_base() -> None:
    """O envelope dos dados não exige endereços seguidos."""
    listed = [
        {"base": 0x40100000, "size": "64K"},
        {"base": 0x40000000, "size": "64K"},
    ]
    check_equal(
        envelope(listed, "data"),
        {"base": 0x40000000, "size": MIB + 64 * KIB},
    )


def test_the_host_cannot_touch_a_hole() -> None:
    """Uma palavra num buraco está fora da RAM do hospedeiro."""
    ram = SegmentedRam((RamPart(0, 16, 0), RamPart(1024, 16, 1)))
    check_equal([(p.first, c) for p, _, c in spans(ram, 8, 8)], [(0, 8)])
    with pytest.raises(ValueError, match="a hole between memories"):
        list(spans(ram, 8, 16))


def test_show_lists_each_memory_with_its_base(tmp_path: Path) -> None:
    """`platform show` traz o mapa, os buracos e os papéis."""
    path = _hole(tmp_path)
    resolved = edit.show(path.parent, path.name).data["resolved"]
    data = [m for m in resolved["memories"] if m["side"] == "data"]
    check_equal(
        [(m["index"], m["type"], m["base"], m["end"]) for m in data],
        [
            (0, "sdram", "0x40000000", "0x40010000"),
            (1, "sram", "0x44000000", "0x44010000"),
        ],
    )
    check_equal(
        resolved["holes"]["data"],
        [{"base": "0x40010000", "size_bytes": 64 * MIB - 64 * KIB}],
    )
    check_equal(
        resolved["data_roles"],
        {"host_words_and_stack": 1, "cache": 0, "fetch": 0},
    )
