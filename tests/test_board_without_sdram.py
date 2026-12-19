"""A platform that uses SDRAM on a board that has none."""

import shutil
from pathlib import Path

import pytest
import yaml
from catalog_support import fresh_board, fresh_platform, write, write_catalog
from multifpga_support import BOARDS, CHIPS, platform_file
from support import check

from riscv_tools.board_check import fit_report
from riscv_tools.board_clocks import clock_plan
from riscv_tools.board_inputs import InputError, load_inputs
from riscv_tools.board_schema import Catalog

TABLE = {
    "family": "fam",
    "unit": "le",
    "coefficients": {
        "core": {"rv32i": 400.0},
        "cache": {
            "icache": {"c0": 0.0, "c1": 2.0},
            "dcache": {"c0": 0.0, "c1": 4.0},
        },
        "per_block_glue": 1.0,
    },
    "error": {"rms_pct": 1.0, "max_pct": 2.0, "map_to_fit_ratio": 1.0},
}


def test_the_fit_estimate_runs_without_the_memory(tmp_path: Path) -> None:
    """The estimate does not stop on the board without SDRAM."""
    board = fresh_board()
    board["resources"]["logic"]["total"] = 100000
    board["resources"]["block_ram"]["blocks"] = 1000
    del board["memories"]["sdram"]
    write_catalog(tmp_path, board)
    write(tmp_path / "boards" / "calibration" / "fam.yaml", TABLE)
    catalog = Catalog.for_root(tmp_path)
    platform = fresh_platform()
    platform["profile"] = "rv32i"
    report, findings = fit_report(platform, "bd", catalog)
    check(report is not None, str(findings))


def test_the_generation_says_the_board_has_no_sdram(tmp_path: Path) -> None:
    """The clock plan refuses it instead of failing on a key."""
    boards = tmp_path / "boards"
    shutil.copytree(BOARDS, boards)
    board = boards / "de0-cv" / "board.yaml"
    data = yaml.safe_load(board.read_text(encoding="utf-8"))
    del data["memories"]["sdram"]
    board.write_text(yaml.safe_dump(data), encoding="utf-8")
    inputs = load_inputs(platform_file("de0-cv"), None, boards, CHIPS)
    with pytest.raises(InputError, match="board has none"):
        clock_plan(inputs)
