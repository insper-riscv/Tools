"""Tests for the instruction memory and data memory names."""

from pathlib import Path
from typing import Any

import pytest
from support import check_equal, check_in, check_not_in

from riscv_tools import memory_names, rtl_names
from riscv_tools.config_files import read_config
from riscv_tools.memory_map.memory import parse_override
from riscv_tools.sim_runner.generics import to_declared

_MAP = """package map_pkg is
\t-- Base da FLASH, em KiB.
\tconstant FLASH_BASE_KIB      : natural  := 4;
\t-- A RAM é alcançada pelo barramento.
\tconstant RAM_ON_BUS          : boolean  := true;
\tconstant RAM_LAST_PAGE       : std_logic_vector(19 downto 0) :=
\t\tx"0000F";
\tconstant IRQ_FLASH_CTRL      : natural  := 3;
end package map_pkg;
"""
_HEADER = "#define RV32_RAM_END 0x00010000\n#define RV32_TOHOST_ADDR 0x1\n"


def _default(folder: Path, *constants: str) -> None:
    """Write a default `config_pkg` that declares the constants."""
    path = folder / "src" / "config_pkg.vhd"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(f"    constant {c} : natural := 0;\n" for c in constants)
    path.write_text(f"package config_pkg is\n{body}end package;\n")


@pytest.mark.parametrize(
    ("constants", "state"),
    [
        (("FLASH_BASE",), memory_names.OLD),
        (("FLASH_BASE", "INSTR_BASE"), memory_names.BOTH),
        (("INSTR_BASE",), memory_names.NEW),
    ],
)
def test_the_default_package_says_how_to_name_the_memories(
    tmp_path: Path, constants: tuple[str, ...], state: str
) -> None:
    """The state follows what the Common-Components declare."""
    _default(tmp_path, *constants)
    check_equal(rtl_names.memory_state(tmp_path), state)


def test_an_rtl_that_has_not_moved_gets_the_same_bytes() -> None:
    """Nothing is added or rewritten."""
    for text, suffix in ((_MAP, ".vhd"), (_HEADER, ".h")):
        check_equal(
            memory_names.spelled_as(text, memory_names.OLD, suffix), text
        )


def test_an_rtl_with_both_names_gets_both() -> None:
    """The earlier constant keeps the value; the current one copies."""
    package = memory_names.spelled_as(_MAP, memory_names.BOTH, ".vhd")
    check_in("constant FLASH_BASE_KIB      : natural  := 4;", package)
    check_in(": natural := FLASH_BASE_KIB;", package)
    check_in("constant INSTR_BASE_KIB", package)
    check_in("constant DATA_LAST_PAGE", package)
    header = memory_names.spelled_as(_HEADER, memory_names.BOTH, ".h")
    check_in("#define RV_DATA_END RV32_RAM_END\n", header)
    check_not_in("RV_TOHOST", header)


def test_a_moved_rtl_sees_only_the_names_by_function() -> None:
    """Identifiers and comments; the controller keeps its name."""
    package = memory_names.spelled_as(_MAP, memory_names.NEW, ".vhd")
    check_in("constant INSTR_BASE_KIB      : natural  := 4;", package)
    check_in("-- Base da memória de instruções, em KiB.", package)
    check_in("-- A memória de dados é alcançada", package)
    check_in("IRQ_FLASH_CTRL", package)
    check_not_in("RAM", package)
    header = memory_names.spelled_as(_HEADER, memory_names.NEW, ".h")
    check_in("#define RV_DATA_END 0x00010000", header)
    linker = "  rom (rx!w) : ORIGIN = 0\n    } >ram AT>rom :x\n"
    moved = memory_names.spelled_as(linker, memory_names.NEW, ".ld")
    check_equal(
        moved, "  instr (rx!w) : ORIGIN = 0\n    } >data AT>instr :x\n"
    )
    check_equal(memory_names.legacy("DATA_STORAGE_BYTES"), "RAM_STORAGE_BYTES")


def test_a_platform_takes_either_spelling() -> None:
    """Keys, regions and symbols go to the inner names."""
    platform: dict[str, Any] = {
        "config": {"instr": "INSTR", "data": "DATA", "addr_widths": ["instr"]},
        "flash": {"region": "INSTR"},
        "generate": {
            "specs": {"instr": "INSTR", "data": "DATA", "data_limit": "x"},
            "bank_specs": [{"instr": "BANK_A_PAYLOAD", "data": "DATA"}],
        },
        "checks": [{"file": "a", "expect": "DATA.base + INSTR.size"}],
    }
    memory_names.current_platform(platform)
    check_equal(
        platform["config"],
        {"rom": "FLASH", "ram": "RAM", "addr_widths": ["rom"]},
    )
    check_equal(platform["flash"], {"region": "FLASH"})
    check_equal(
        platform["generate"]["specs"],
        {"rom": "FLASH", "ram": "RAM", "ram_limit": "x"},
    )
    check_equal(platform["generate"]["bank_specs"][0]["ram"], "RAM")
    check_equal(platform["checks"][0]["expect"], "RAM.base + FLASH.size")


def test_the_two_spellings_with_different_values_are_refused() -> None:
    """Neither one wins in silence."""
    with pytest.raises(ValueError, match="different values"):
        memory_names.current_platform({"config": {"rom": "A", "instr": "B"}})


def test_a_project_config_takes_either_spelling(tmp_path: Path) -> None:
    """A file that extends another may use the other spelling."""
    (tmp_path / "base.yaml").write_text("memory: {rom_base: 1}\n")
    (tmp_path / "config.yaml").write_text(
        "extends: base.yaml\n"
        "memory: {instr_base: 2, data_words: 3}\n"
        "quartus: {instr_mem_names: [INST]}\n"
        "act: {data_tests: []}\n"
    )
    found = read_config(tmp_path / "config.yaml")
    check_equal(found["memory"], {"rom_base": 2, "ram_words": 3})
    check_equal(found["quartus"], {"rom_mem_names": ["INST"]})
    check_equal(found["act"], {"ram_tests": []})


def test_the_memory_option_takes_instr_and_data() -> None:
    """The same choice as with the earlier keys."""
    check_equal(
        parse_override("instr=ext,data=int"),
        parse_override("rom=ext,ram=int"),
    )


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--config", "c", "load-flash", "x"], "load-instr"),
        (["--root", "load-ram", "zero-ram"], "zero-data"),
        (["write-instr", "a.mif"], "write-instr"),
    ],
)
def test_an_earlier_command_name_still_runs(
    argv: list[str], expected: str
) -> None:
    """Only the command is rewritten, never the value of an option."""
    found = memory_names.current_argv(argv)
    check_in(expected, found)
    check_equal(len(found), len(argv))


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("i_flash_data", "i_imem_data"),
        ("o_rom_addr2", "o_imem_addr2"),
        ("o_ram_wren", "o_dmem_wren"),
        ("o_ramd_addr", "o_dmemd_addr"),
        ("o_flash_cmd_valid", "o_flash_cmd_valid"),
        ("o_if_rden", "o_if_rden"),
    ],
)
def test_the_ports_of_the_direct_memories(name: str, expected: str) -> None:
    """The ports of the FLASH controller are about the chip."""
    check_equal(memory_names.port(name), expected)


def test_a_generic_takes_the_name_the_top_declares() -> None:
    """Either spelling reaches a toplevel with either one."""
    written = {"ROM_EXTERNAL": True, "DATA_FILE": "a.hex"}
    check_equal(
        to_declared(written, {"instr_external", "ram_file"}),
        {"instr_external": True, "ram_file": "a.hex"},
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("rom_end_kib", "instr_end_kib"),
        ("ram_end_kib", "data_end_kib"),
        ("rom_size_bytes", "instr_size_bytes"),
        ("ram_size_bytes", "data_size_bytes"),
    ],
)
def test_the_limits_and_sizes_take_either_spelling(old: str, new: str) -> None:
    """The limits and the sizes of the two memories are generics too."""
    check_equal(to_declared({old: 1}, {new}), {new: 1})
    check_equal(to_declared({new: 1}, {old}), {old: 1})


def test_the_testbench_environment_carries_both() -> None:
    """A testbench reads either variable."""
    check_equal(
        memory_names.environment({"RAM_BASE": "1"}),
        {"RAM_BASE": "1", "DATA_BASE": "1"},
    )
    check_equal(
        memory_names.both_keys({"rom_bytes": 4, "icache_bits": 0}),
        {"rom_bytes": 4, "instr_bytes": 4, "icache_bits": 0},
    )
