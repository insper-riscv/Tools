"""Testes da SRAM com o carregador, dividida e entre várias memórias."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from multifpga_support import BOARDS, CHIPS
from several_support import (
    board_changes,
    generate_project,
    map_problems,
    top_of,
    write_platform,
)
from support import check_equal, check_in, check_not_in

from riscv_tools import ram_load, ram_target, ram_zero, rom_writer
from riscv_tools.app_api.memory_support import of_board
from riscv_tools.board_schema import Catalog
from riscv_tools.flash_load import FlashImage
from riscv_tools.jtag import JtagLink
from riscv_tools.memory_map import config_from_platform
from riscv_tools.sdram_debug import core as sdram_core
from riscv_tools.sdram_windows import Window

KIB = 1024
DATA = 0x40000000
CACHE = {"size_bits": 32768}
LINK = JtagLink(hardware_name="cable", device_name="device")


def _segment(kind: str, size: str = "64K", **extra: Any) -> dict[str, Any]:
    """Escreve um segmento no barramento."""
    return {"type": kind, "size": size, "on_bus": True, **extra}


def _write(
    tmp_path: Path,
    code: list[dict[str, Any]],
    data: list[dict[str, Any]],
    end: int,
) -> Path:
    """Grava uma plataforma da DE2-115 com as memórias dadas."""
    code[0] = {"base": 0x1000, "cache": CACHE} | code[0]
    data[0] = {"base": DATA, "cache": CACHE} | data[0]
    changes = board_changes(end) | {
        "config": {"instr": "INSTR", "data": "DATA"}
    }
    memory = {"instructions": code, "data": data}
    return write_platform(tmp_path, memory, "de2-115", changes)


def _missing(text: str, expected: tuple[str, ...]) -> list[str]:
    """Lista os trechos que o texto não tem."""
    return [item for item in expected if item not in text]


def test_the_instructions_in_the_sram_get_the_loader(
    tmp_path: Path,
) -> None:
    """O subsistema tem a casca, o mestre, a porta e o controlador."""
    path = _write(
        tmp_path, [_segment("sram")], [_segment("emulated")], DATA + 64 * KIB
    )
    check_equal(map_problems(path), "")
    top = top_of(generate_project(path))
    expected = (
        "o_imem_addr => fl_addr",
        "sxc_addr <= std_logic_vector(unsigned(fl_addr) - unsigned'(x\""
        '00001000"));',
        "entity work.sdram_jtag_shell generic map (instance_index => 4",
        "o_core_hold => sx_halt",
        "entity work.ram_dbg_port",
        "soc_rst <= rst_sr(1) or sx_halt;",
        "fl_busy <= fl_rden and not sxc_ready;",
        "sxm_wren <= '0';",
    )
    check_equal(_missing(top, expected), [])
    check_not_in("entity work.ram_port_arbiter", top)
    cfg = config_from_platform(path)
    check_equal(
        cfg["memory"]["sram_code"],
        {"base": 0x1000, "size": 64 * KIB, "offset": 0, "instance": 4},
    )


def test_the_sram_and_the_virtual_debug_take_distinct_nodes(
    tmp_path: Path,
) -> None:
    """Cada nó Virtual JTAG do topo tem o seu índice."""
    path = _write(
        tmp_path, [_segment("sram")], [_segment("emulated")], DATA + 64 * KIB
    )
    platform = yaml.safe_load(path.read_text("utf-8"))
    platform["core"].setdefault("parameters", {})["DBG_JTAG"] = "VIRTUAL"
    platform["core"]["parameters"]["DBG_MODULE"] = True
    platform["core"]["extensions"].append("Sdext")
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    top = top_of(generate_project(path))
    check_in("debug_vjtag : entity work.virtual_jtag", top)
    check_in("entity work.sdram_jtag_shell", top)
    found = re.findall(r"instance_index => (\d+)", top)
    check_equal(sorted(found), sorted(set(found)))


def test_the_two_sides_share_the_chip(tmp_path: Path) -> None:
    """Dados e instruções entram no árbitro, cada um com o offset."""
    code = [_segment("sram", offset=0)]
    data = [_segment("sram", offset="1M", fetch=True)]
    path = _write(tmp_path, code, data, DATA + 64 * KIB)
    check_equal(map_problems(path), "")
    top = top_of(generate_project(path))
    expected = (
        "sxd_addr <= std_logic_vector(unsigned(rd_addr) - unsigned'(x\""
        '3FF00000"));',
        "entity work.flash_arbiter",
        "entity work.ram_port_arbiter",
        "rd_ready <= sxd_ready;",
        "ri_ready <= sxi_ready;",
    )
    check_equal(_missing(top, expected), [])
    check_equal(top.count("entity work.sram_ctrl"), 1)
    segments = config_from_platform(path)["memory"]["data_segments"]
    check_equal(
        [(s["backend"], s["instance"], s["chip_word"]) for s in segments],
        [("sdram_debug", 4, 256 * KIB)],
    )


@pytest.mark.parametrize(
    ("code_offset", "data_offset", "message"),
    [
        (None, None, "each needs an offset"),
        (0, 0x8000, "overlap in the chip"),
        (0, 0x800, "multiples of 4096"),
    ],
)
def test_a_shared_chip_without_a_split_is_refused(
    tmp_path: Path,
    code_offset: int | None,
    data_offset: int | None,
    message: str,
) -> None:
    """Sem os dois `offset`, ou sobrepostos, os lados se estragam."""
    code = [_segment("sram")]
    data = [_segment("sram")]
    if code_offset is not None:
        code[0]["offset"] = code_offset
    if data_offset is not None:
        data[0]["offset"] = data_offset
    path = _write(tmp_path, code, data, DATA + 64 * KIB)
    check_in(message, map_problems(path))


def test_the_sram_serves_among_several_instruction_memories(
    tmp_path: Path,
) -> None:
    """A SRAM entra no decodificador como dado atrasado."""
    code = [_segment("emulated"), _segment("sram")]
    path = _write(tmp_path, code, [_segment("emulated")], DATA + 64 * KIB)
    check_equal(map_problems(path), "")
    top = top_of(generate_project(path))
    expected = (
        "late_rdata => (false, true)",
        "rs_ready(1) <= sr_ready;",
        "sxc_addr <= std_logic_vector(unsigned(sr_addr) - unsigned'(x\""
        '00011000"));',
        "flash_halt <= em0_halt;",
        "soc_rst <= rst_sr(1) or flash_halt or sx_halt;",
    )
    check_equal(_missing(top, expected), [])


def _several_data(tmp_path: Path) -> Path:
    """Três memórias de dados: emulada, SDRAM e SRAM."""
    data = [_segment("emulated"), _segment("sdram"), _segment("sram")]
    return _write(tmp_path, [_segment("emulated")], data, DATA + 192 * KIB)


def _seventh(_link: JtagLink, _cfg: dict[str, Any]) -> int:
    """Responde o índice 7 para qualquer nome."""
    return 7


def _config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Monta a configuração das três memórias, a RAM0 no índice 7."""
    cfg = config_from_platform(_several_data(tmp_path))
    cfg["quartus"] = dict[str, Any]()
    monkeypatch.setattr("riscv_tools.mem_edit.ram_instance", _seventh)
    return cfg


@dataclass
class _Chips:
    """Responde ao script de depuração com um chip por instância."""

    calls: list[tuple[Any, ...]] = field(default_factory=list[tuple[Any, ...]])

    def __call__(self, link: JtagLink, _script: str, *args: Any) -> Any:
        """Anota a instância e responde zeros."""
        self.calls.append((link.sdram_instance, *args[:2]))
        count = int(args[2]) if args[0] == "read" else 0
        stdout = "WORDS=" + " ".join("0" for _ in range(count))
        return type("Completed", (), {"stdout": stdout})()


def _bench(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[ram_target.RamTarget, _Chips]:
    """Monta o alvo das três memórias e os chips de mentira."""
    target = ram_target.target_from_config(
        _config(tmp_path, monkeypatch), LINK
    )
    chips = _Chips()
    monkeypatch.setattr(sdram_core, "run_tcl", chips)
    return target, chips


def test_the_host_reaches_each_memory_by_its_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A palavra vai à instância da memória que a guarda."""
    target, chips = _bench(tmp_path, monkeypatch)
    words = 16 * KIB
    ram_target.read_words(LINK, target, words, 1)
    ram_target.write_word(LINK, target, 2 * words + 5, 1)
    ram_target.read_words(LINK, target, 2 * words - 1, 2)
    check_equal(
        chips.calls,
        [
            (3, "read", 0),
            (4, "write", 5),
            (3, "read", words - 1),
            (4, "read", 0),
        ],
    )
    with pytest.raises(ValueError, match="outside the data region"):
        ram_target.read_words(LINK, target, 3 * words, 1)


def test_zero_and_load_cross_the_memories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zerar e carregar passam por cada memória."""
    target, chips = _bench(tmp_path, monkeypatch)
    blank: list[int] = []

    def full(_link: JtagLink, instance: int, _mif: Path) -> None:
        blank.append(instance)

    monkeypatch.setattr("riscv_tools.mem_edit.write_full", full)
    ram_zero.zero_ram(LINK, target, 48 * KIB)
    check_equal(blank, [7])
    check_equal([c[:2] for c in chips.calls], [(3, "fill"), (4, "fill")])
    chips.calls.clear()
    segment = ram_load.Segment("x", DATA + 128 * KIB - 4, bytes(8))
    options = ram_load.LoadOptions(
        verify=False,
        target=cast("ram_target.SegmentedRam", target),
    )
    ram_load.load_ram(LINK, [segment], DATA, None, options)
    check_equal([c[:2] for c in chips.calls], [(3, "load"), (4, "load")])


def test_the_program_of_the_sram_goes_through_its_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Só a SRAM grava e o núcleo recomeça sozinho."""
    mif = tmp_path / "program.mif"
    mif.write_text(
        "DATA_RADIX=HEX;\nCONTENT BEGIN\n400 : 00000013;\nEND;\n", "utf-8"
    )
    loads: list[tuple[int, int, int]] = []

    def load(link: JtagLink, window: Window, image: FlashImage) -> int:
        loads.append((link.sdram_instance, window.offset, len(image.data)))
        return 0

    monkeypatch.setattr("riscv_tools.flash_load.load_flash", load)
    cfg: dict[str, Any] = {
        "quartus": {},
        "memory": {
            "instr_base": 0x1000,
            "sram_code": {
                "base": 0x1000,
                "size": 4096,
                "offset": 8192,
                "instance": 4,
            },
        },
    }
    check_equal(rom_writer.write_rom_configured(LINK, cfg, mif), True)
    check_equal(loads, [(4, 8192, 4)])


def test_describe_lists_what_each_side_takes() -> None:
    """O app lê os tipos, o carregador e o máximo."""
    catalog = Catalog(BOARDS, CHIPS)
    found = of_board(catalog.load_board("de2-115"))
    check_equal(found["shared_chips"], ["sdram", "sram"])
    sram = found["instructions"]["types"][-1]
    check_equal(
        (sram["type"], sram["max"], sram["loader"], sram["needs_cache"]),
        ("sram", 1, "any", None),
    )
    names = [t["type"] for t in found["data"]["types"]]
    check_equal(names, ["emulated", "onchip", "sdram", "sram"])
    small = of_board(catalog.load_board("de0-cv"))
    check_equal(small["shared_chips"], ["sdram"])


def test_a_top_without_the_subsystem_gets_no_blank_line(
    tmp_path: Path,
) -> None:
    """Sem SRAM o topo sai como antes dela existir."""
    path = _write(
        tmp_path,
        [_segment("emulated")],
        [_segment("emulated")],
        DATA + 64 * KIB,
    )
    result = generate_project(path)
    text = next(t for n, t in result.files.items() if n.endswith("_top.vhd"))
    check_not_in("\n\n\nend architecture", text)
    check_not_in("sram", text.lower())
