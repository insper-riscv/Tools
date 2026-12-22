"""Conferências da plataforma: setor zero, fim da BOOT e booleanos."""

from copy import deepcopy
from pathlib import Path
from typing import Any

from support import MAP_REGIONS, check_equal, check_in

from riscv_tools.config_package.config_coherence import coherence_problems
from riscv_tools.core_map.core_checks import boot_size_problems
from riscv_tools.memory_choice import banks


def test_a_zero_sector_is_a_problem_of_the_banks() -> None:
    """`sector_bytes: 0` é relatado, sem divisão por zero."""
    platform: dict[str, Any] = {
        "regions": MAP_REGIONS,
        "instr_banks": {
            "region": "INSTR",
            "banks": [{"name": "A", "base": "0x800", "size": "4K"}],
        },
        "_segments": {"instructions": [{"sector_bytes": 0}]},
    }
    found = banks.problems(platform)
    check_in("sector_bytes", " ".join(str(p) for p in found))


def test_the_wait_loop_is_measured_from_the_end_of_the_boot() -> None:
    """A V-B2 usa base + tamanho da memória de boot."""
    regions = deepcopy(MAP_REGIONS)
    regions[0] |= {"base": "0x1000", "size": "2K"}
    platform = {"regions": regions, "boot": {"wait_restart": "0x17F8"}}
    found = " ".join(str(p) for p in boot_size_problems(platform))
    check_in("V-B2", found)


def test_vhdl_booleans_are_compared_in_any_case(tmp_path: Path) -> None:
    """`TRUE` e `False` são booleanos, e a diferença é vista."""
    constant = "constant MEM_L1I : boolean := {};\n"
    (tmp_path / "map.vhd").write_text(constant.format("TRUE"))
    (tmp_path / "config.vhd").write_text(constant.format("False"))
    platform = {
        "generate": {
            "vhdl": {"path": "map.vhd"},
            "config_pkg": {"path": "config.vhd"},
        }
    }
    found = coherence_problems(platform, tmp_path)
    check_equal(len(found), 1)
