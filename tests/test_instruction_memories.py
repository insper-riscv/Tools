"""Testes de várias memórias de instrução numa plataforma."""

import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import BOARDS, CHIPS, platform_file
from support import check_equal, check_in, check_not_in
from test_board_fit import TABLE

from riscv_tools import (
    board_check,
    instruction_images,
    memory_map,
    quartus_program,
)
from riscv_tools.app_api.bank_choice import entry_address
from riscv_tools.board_generate import Generated, GenerateRequest, generate
from riscv_tools.board_inputs import InputError
from riscv_tools.board_schema import Catalog
from riscv_tools.board_schema.platform_fields import read_platform_file
from riscv_tools.memory_map import banks as banks_of
from riscv_tools.memory_map import (
    config_from_platform,
    load_platform,
    validate_platform,
)
from riscv_tools.memory_map.parts import linked_bytes, parts
from riscv_tools.quartus_program import core as program_core
from riscv_tools.sdram_windows import windows_from_platform

KIB = 1024
CACHE = {"size_bits": 32768}
_OUTSIDE = ("sdram", "flash", "sram", "emulated")


def _segment(kind: str, size: str, **extra: Any) -> dict[str, Any]:
    """Escreve um segmento no barramento."""
    return {"type": kind, "size": size, "on_bus": kind in _OUTSIDE, **extra}


def _first(kind: str, size: str = "64K", **extra: Any) -> dict[str, Any]:
    """Escreve o primeiro segmento, com a cache."""
    return _segment(kind, size, cache=CACHE, **extra)


def _write(
    tmp_path: Path,
    instructions: list[dict[str, Any]],
    board: str = "de2-115",
    **changes: Any,
) -> Path:
    """Grava uma plataforma de placa com as memórias dadas."""
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    platform["memory"]["instructions"] = instructions
    platform["memory"]["data"] = [
        _segment("emulated", "64K", base=0x40000000, cache=CACHE)
    ]
    platform["reserved"] = {
        "tohost": {"base": 0x4000FFE8, "size": 8},
        "fromhost": {"base": 0x4000FFF0, "size": 8},
    }
    platform.pop("flash", None)
    platform.setdefault("peripherals", {}).pop("FLASH_CTRL", None)
    interrupts: dict[str, Any] = platform.get("interrupts") or {}
    sources: list[dict[str, Any]] = interrupts.get("sources") or []
    if sources:
        interrupts["sources"] = [s for s in sources if s["name"] != "FLASH"]
    platform.update(changes)
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return path


def _generate(path: Path) -> Generated:
    """Gera o projeto da plataforma."""
    return generate(
        GenerateRequest(path, None, BOARDS, CHIPS, accept_inferred=True)
    )


def _top(result: Generated) -> str:
    """Dá o topo com os brancos juntados."""
    top = next(t for n, t in result.files.items() if n.endswith("_top.vhd"))
    return " ".join(top.split())


def _problems(path: Path) -> str:
    """Junta os problemas do mapa."""
    return " | ".join(str(p) for p in validate_platform(load_platform(path)))


def _emulated_pair() -> list[dict[str, Any]]:
    """Duas memórias emuladas."""
    return [_first("emulated"), _segment("emulated", "32K")]


def test_the_bases_left_out_follow_one_another(tmp_path: Path) -> None:
    """A primeira vem depois do boot e a segunda depois da primeira."""
    platform = load_platform(_write(tmp_path, _emulated_pair()))
    check_equal(
        [(p.base, p.size, p.storage_bytes) for p in parts(platform)],
        [(0x1000, 64 * KIB, 128 * KIB), (0x11000, 32 * KIB, 32 * KIB)],
    )
    flash = platform["regions"][1]
    check_equal((flash["base"], flash["size"]), (0x1000, 96 * KIB))
    check_equal(_problems(tmp_path / "platform.yaml"), "")


def test_one_memory_has_no_parts(tmp_path: Path) -> None:
    """O caminho de uma memória só fica o mesmo."""
    platform = load_platform(_write(tmp_path, [_first("emulated")]))
    check_equal(parts(platform), [])


@pytest.mark.parametrize(
    ("second", "message"),
    [
        (_segment("sram", "64K"), "cannot share the side"),
        (_segment("onchip", "64K"), "only the first memory"),
        (_segment("emulated", "64K", cache=CACHE), "has a cache"),
        (_segment("emulated", "6K"), "multiple of 4096"),
        (_segment("flash", "64K", latency={"first": 2}), "only valid with"),
        (_segment("emulated", "64K", offset=0), "only valid with"),
        ({"type": "emulated", "size": "64K"}, "on_bus: true"),
        (_segment("emulated", "64K", base=0x10000), "overlaps"),
        (_segment("emulated", "4K", base=0), "starts before the first"),
        (_segment("emulated", "4K", base=0x20200), "multiple of 1024"),
    ],
)
def test_a_second_memory_outside_the_limits_is_refused(
    tmp_path: Path, second: dict[str, Any], message: str
) -> None:
    """Cada limite diz o que falta."""
    path = _write(tmp_path, [_first("emulated"), second])
    with pytest.raises(ValueError, match=message):
        load_platform(path)


@pytest.mark.parametrize("kind", ["flash", "sdram"])
def test_a_chip_appears_once(tmp_path: Path, kind: str) -> None:
    """A placa tem um chip de cada."""
    path = _write(tmp_path, [_first(kind), _segment(kind, "64K")])
    with pytest.raises(ValueError, match=f"two segments of type {kind}"):
        load_platform(path)


def test_an_asic_has_one_instruction_memory(tmp_path: Path) -> None:
    """O topo ASIC não tem o decodificador."""
    path = _write(tmp_path, _emulated_pair(), target="asic")
    check_in("an ASIC platform has one", _problems(path))


def test_the_ram_on_the_chip_does_not_take_the_rom_off(
    tmp_path: Path,
) -> None:
    """`--memory rom=int` não cabe com várias memórias."""
    path = _write(tmp_path, _emulated_pair())
    platform = load_platform(path)
    try:
        memory_map.set_memory_override("rom=int,icache=off")
        found = " ".join(str(p) for p in validate_platform(platform))
    finally:
        memory_map.set_memory_override(None)
    check_in("need the ROM on the bus", found)


def test_the_banks_stay_inside_the_first_memory(tmp_path: Path) -> None:
    """O boot salta para a primeira memória."""
    banks = [
        {"name": "A", "base": 0x1000, "size": "32K"},
        {"name": "B", "base": 0x11000, "size": "32K"},
    ]
    flash = {"region": "FLASH", "banks": banks}
    path = _write(tmp_path, _emulated_pair(), flash=flash)
    found = " ".join(str(p) for p in banks_of.problems(load_platform(path)))
    check_in("flash bank B", found)
    check_not_in("flash bank A", found)


def _clocks(**more: int) -> dict[str, Any]:
    """Os relógios das fixtures, com os pedidos a mais."""
    clocks: dict[str, Any] = {
        "core": {"mhz": 50, "phase_ps": 8250},
        "fetch": {"mhz": 50, "phase_ps": 0},
    }
    return clocks | {name: {"mhz": mhz} for name, mhz in more.items()}


def test_two_emulated_memories_get_the_decoder(tmp_path: Path) -> None:
    """O SoC fala com o decodificador, um bloco por memória."""
    result = _generate(_write(tmp_path, _emulated_pair(), "de0-cv"))
    top = _top(result)
    expected = (
        "o_flash_addr => fm_addr",
        "slaves => 2, window_bits => 26, base_kib => 4, "
        "size_kib => (64, 32), late_rdata => (false, false)",
        "constant FLASH0_STORAGE_BYTES : positive := 131072;",
        "em1_offset <= std_logic_vector(unsigned(em1_addr) - "
        "to_unsigned(69632, 32));",
        'init_file => "./init_flash1.mif"',
        "flash_halt <= em0_halt;",
        "soc_rst <= rst_sr(1) or flash_halt;",
        "rs_rdata(63 downto 32) <= em1_rdata;",
    )
    check_equal([text for text in expected if text not in top], [])
    check_equal(top.count("entity work.flash_jtag_shell"), 1)
    check_in("memory 1 is loaded only", " ".join(result.warnings))


def test_a_nor_first_keeps_the_nor_backend(tmp_path: Path) -> None:
    """A NOR em primeiro conta o deslocamento a partir da FLASH."""
    listed = [_first("flash"), _segment("emulated", "64K")]
    path = _write(tmp_path, listed, clocks=_clocks(mem=100))
    top = _top(_generate(path))
    check_in("unsigned(fx_addr) - to_unsigned(FLASH_BASE_KIB * 1024", top)
    check_in("size_kib => (64, 64)", top)
    check_in("rs_ready(0) <= fx_ready;", top)
    check_in("fcmd_valid <= '0';", top)
    check_not_in("ncmd_", top)


def test_a_nor_after_the_first_takes_no_commands(tmp_path: Path) -> None:
    """A NOR depois da primeira conta da própria faixa, sem comandos."""
    listed = [_first("emulated"), _segment("flash", "64K")]
    path = _write(tmp_path, listed, clocks=_clocks(mem=100))
    result = _generate(path)
    top = _top(result)
    check_in("unsigned(fx_addr) - to_unsigned(69632, 32)", top)
    check_in("ncmd_valid <= '0';", top)
    check_in("i_cmd_valid => ncmd_valid", top)
    check_in("no tool writes it", " ".join(result.warnings))


def _emulated_and_sdram(
    tmp_path: Path, data: str = "emulated"
) -> dict[str, Any]:
    """Uma emulada e depois a SDRAM, com a RAM pedida."""
    second = _segment("sdram", "64K")
    listed = [_first("emulated"), second]
    path = _write(tmp_path, listed, "de0-cv", clocks=_clocks(mem=100))
    platform: dict[str, Any] = yaml.safe_load(path.read_text("utf-8"))
    if data == "sdram":
        platform["memory"]["instructions"][1] = second | {"offset": "1M"}
        platform["memory"]["data"] = [
            _segment("sdram", "64K", base=0x40000000, offset=0, cache=CACHE)
        ]
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return load_platform(path)


def test_the_sdram_segment_has_its_face_and_its_halt(
    tmp_path: Path,
) -> None:
    """A SDRAM entra no decodificador como dado atrasado."""
    platform = _emulated_and_sdram(tmp_path)
    top = _top(_generate(tmp_path / "platform.yaml"))
    check_in("late_rdata => (false, true)", top)
    check_in("rs_ready(1) <= sf_ready;", top)
    check_in("flash_halt <= em0_halt or sd_halt;", top)
    check_in("sf_addr_c <= sf_addr;", top)
    window = windows_from_platform(platform)["FLASH"]
    check_equal(
        (window.base, window.size, window.offset),
        (0x11000, 64 * KIB, 0x11000),
    )


def test_the_sdram_segment_shares_the_chip_with_the_ram(
    tmp_path: Path,
) -> None:
    """Um controlador só, com os deslocamentos de cada um."""
    platform = _emulated_and_sdram(tmp_path, data="sdram")
    top = _top(_generate(tmp_path / "platform.yaml"))
    check_equal(top.count("entity work.sdram_ctrl"), 1)
    check_in("i_addr => rd_addr_c", top)
    windows = windows_from_platform(platform)
    check_equal(windows["FLASH"].offset, 1024 * KIB)
    check_equal(windows["RAM"].offset, 0)


def test_a_board_without_the_chip_is_refused(tmp_path: Path) -> None:
    """A DE0-CV não tem NOR."""
    listed = [_first("emulated"), _segment("flash", "64K")]
    path = _write(tmp_path, listed, "de0-cv", clocks=_clocks(mem=100))
    with pytest.raises(InputError, match="nor"):
        _generate(path)


def test_each_emulated_memory_counts_in_the_fit(tmp_path: Path) -> None:
    """O cabimento soma o bloco de cada memória emulada."""
    boards = tmp_path / "boards"
    shutil.copytree(BOARDS, boards)
    family = boards / "families" / "cyclone-v.yaml"
    named = yaml.safe_load(family.read_text("utf-8"))
    named["calibration"] = "calibration.yaml"
    family.write_text(yaml.safe_dump(named, sort_keys=False), "utf-8")
    table = TABLE | {"family": "cyclone-v", "unit": "alm"}
    (boards / "calibration.yaml").write_text(yaml.safe_dump(table), "utf-8")
    listed = [_first("emulated"), _segment("emulated", "2M")]
    path = _write(tmp_path, listed, "de0-cv")
    _, found = board_check.fit_report(
        read_platform_file(path), "de0-cv", Catalog(boards, CHIPS)
    )
    check_in("emulated memory needs", " ".join(str(f) for f in found))


def test_a_segment_bigger_than_its_chip_is_refused(tmp_path: Path) -> None:
    """A capacidade é conferida memória por memória."""
    listed = [_first("emulated"), _segment("flash", "16M")]
    path = _write(tmp_path, listed, clocks=_clocks(mem=100))
    found = board_check.check_platform(
        read_platform_file(path),
        tmp_path,
        catalog=Catalog(BOARDS, CHIPS),
        accept_inferred_pins=True,
    )
    check_in("region FLASH1 16", " ".join(str(f) for f in found))


def test_the_images_are_split_by_memory(tmp_path: Path) -> None:
    """Cada memória emulada recebe a sua parte do programa."""
    several = parts(load_platform(_write(tmp_path, _emulated_pair())))
    words = [0] * (0x11000 // 4 + 2)
    words[0x1000 // 4] = 0x11
    words[0x11000 // 4] = 0x22
    files = instruction_images.split(several, words)
    check_equal(sorted(files), ["init.mif", "init_flash1.mif"])
    check_in("DEPTH=32768;", files["init.mif"])
    check_in("0400 : 00000011;", files["init.mif"])
    check_not_in("00000022", files["init.mif"])
    check_in("DEPTH=8192;", files["init_flash1.mif"])
    check_in("0000 : 00000022;", files["init_flash1.mif"])


def test_only_the_first_memory_is_written_at_run_time(
    tmp_path: Path,
) -> None:
    """Um programa que passa da primeira memória é recusado."""
    mif = tmp_path / "program.mif"
    body = "    0000 : 00000001;\n    [0001..0007] : 00000000;"
    mif.write_text(f"DATA_RADIX=HEX;\nCONTENT BEGIN\n{body}\nEND;\n", "utf-8")
    cut = instruction_images.first_only(mif, 16)
    check_equal(instruction_images.words_of(cut), [1, 0, 0, 0])
    check_equal(instruction_images.first_only(mif, 32), mif)
    mif.write_text(
        "DATA_RADIX=HEX;\nCONTENT BEGIN\n0005 : 00000002;\nEND;\n", "utf-8"
    )
    with pytest.raises(ValueError, match="past the first"):
        instruction_images.first_only(mif, 16)


def test_a_full_compile_splits_the_program_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A compilação completa não deixa o segundo bloco velho."""
    names = {"rom": "FLASH", "ram": "RAM"}
    platform = _write(tmp_path, _emulated_pair(), config=names)
    cfg = config_from_platform(platform)
    several = instruction_images.emulated_of(cfg)
    check_equal([p.index for p in several], [0, 1])
    program = tmp_path / "program.mif"
    program.write_text(
        "DATA_RADIX=HEX;\nCONTENT BEGIN\n4400 : 00000022;\nEND;\n",
        "utf-8",
    )
    monkeypatch.setattr(program_core, "_run_captured", len)
    project = quartus_program.QuartusProject("cable", tmp_path, "p", "s", [])
    quartus_program.full_reconfigure(
        project,
        quartus_program.MifInit("init.mif", program, tuple(several)),
    )
    second = (tmp_path / "init_flash1.mif").read_text("utf-8")
    check_in("0000 : 00000022;", second)


def _loose() -> list[dict[str, Any]]:
    """Três emuladas soltas, as duas últimas fora de ordem."""
    return [
        _first("emulated"),
        _segment("emulated", "32K", base=0x80000),
        _segment("emulated", "32K", base=0x40000),
    ]


def test_later_memories_may_sit_anywhere_above(tmp_path: Path) -> None:
    """O envelope vai até a mais alta e o topo diz as bases."""
    path = _write(tmp_path, _loose())
    platform = load_platform(path)
    check_equal([p.base for p in parts(platform)], [0x1000, 0x80000, 0x40000])
    check_equal(platform["regions"][1]["size"], 0x88000 - 0x1000)
    check_equal(linked_bytes(platform, 0x87000), 64 * KIB)
    check_equal(_problems(path), "")
    top = _top(_generate(path))
    check_in(
        "bases_kib => (4, 512, 256), hole_wait => 3, size_kib => (64, 32, 32)",
        top,
    )


def test_a_memory_above_the_ram_is_refused(tmp_path: Path) -> None:
    """A FLASH fica abaixo da RAM."""
    high = _segment("emulated", "4K", base=0x40000000)
    path = _write(tmp_path, [_first("emulated"), high])
    check_in("overlap", _problems(path))


def test_the_linker_takes_the_whole_run_without_holes(
    tmp_path: Path,
) -> None:
    """Sem buracos o linker usa todas as memórias."""
    platform = load_platform(_write(tmp_path, _emulated_pair()))
    check_equal(linked_bytes(platform, 96 * KIB), 96 * KIB)


@pytest.mark.parametrize(("banked", "base"), [(False, 0x800), (True, 0x1000)])
def test_the_first_memory_follows_the_boot(
    tmp_path: Path, banked: bool, base: int
) -> None:
    """Colada na BOOT; com bancos, a calculada é o setor seguinte."""
    first: dict[str, Any] = {"type": "onchip", "size": "64K"}
    memory = {
        "boot": {"base": 0, "size": "2K"},
        "instructions": [first],
        "data": [{"type": "onchip", "base": 0x100000, "size": "64K"}],
    }
    platform: dict[str, Any] = {"memory": memory}
    if banked:
        platform["flash"] = {"banks": [{"name": "A"}]}
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(platform), "utf-8")
    check_equal(load_platform(path)["regions"][1]["base"], base)
    # Colada continua válida com os bancos.
    first["base"] = 0x800
    path.write_text(yaml.safe_dump(platform), "utf-8")
    check_equal(load_platform(path)["regions"][1]["base"], 0x800)
    first["base"] = 0x2000
    path.write_text(yaml.safe_dump(platform), "utf-8")
    with pytest.raises(ValueError, match=rf"must be {base:#x}"):
        load_platform(path)


def test_the_entry_without_a_base_is_after_the_boot() -> None:
    """O app calcula a base como o carregador."""
    document = {
        "memory": {
            "boot": {"base": 0, "size": "4K"},
            "instructions": [{"type": "emulated", "size": "64K"}],
        }
    }
    check_equal(entry_address(document), "0x00001000")
