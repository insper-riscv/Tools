"""A regra dos chips: FLASH só instruções, RAM nos dois lados."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import BOARDS, CHIPS, platform_file
from several_support import without_flash
from support import check_equal, check_in

from riscv_tools import board_check
from riscv_tools.board_schema import Catalog
from riscv_tools.board_schema.platform_fields import read_platform_file
from riscv_tools.memory_map import load_platform

MIB = 1 << 20
KIB = 1024
CACHE = {"size_bits": 32768}


def _chip(
    kind: str, size: int, base: int | None = None, offset: int | None = None
) -> dict[str, Any]:
    """Escreve um segmento num chip da placa."""
    segment: dict[str, Any] = {
        "type": kind,
        "size": size,
        "on_bus": True,
        "cache": CACHE,
    }
    if base is not None:
        segment["base"] = base
    if offset is not None:
        segment["offset"] = offset
    return segment


def _written(
    tmp_path: Path,
    board: str,
    instructions: list[dict[str, Any]],
    data: list[dict[str, Any]],
) -> Path:
    """Grava a plataforma da placa com as memórias dadas."""
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    platform["memory"]["instructions"] = instructions
    platform["memory"]["data"] = data
    platform["reserved"] = {
        "tohost": {"base": 0x40000FE8, "size": 8},
        "fromhost": {"base": 0x40000FF0, "size": 8},
    }
    platform["clocks"]["mem"] = {"mhz": 100}
    without_flash(platform)
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return path


def _errors(path: Path) -> str:
    """Junta os erros do validador e do cabimento."""
    found = board_check.check_platform(
        read_platform_file(path), path.parent, catalog=Catalog(BOARDS, CHIPS)
    )
    return " | ".join(s for s in map(str, found) if s.startswith("E "))


def _doom(data: int, code: int) -> tuple[list[dict[str, Any]], ...]:
    """Dados no começo do chip e instruções no topo, como o DOOM."""
    return (
        [_chip("sdram", code - 4 * KIB, 0x1000, offset=data + 4 * KIB)],
        [_chip("sdram", data, 0x40000000, offset=0)],
    )


def test_the_sdram_is_split_between_data_and_instructions(
    tmp_path: Path,
) -> None:
    """60 MiB de dados e 4 MiB de instruções cabem nos 64 MiB."""
    instructions, data = _doom(60 * MIB, 4 * MIB)
    path = _written(tmp_path, "de0-cv", instructions, data)
    load_platform(path)
    check_equal(_errors(path), "")


def test_the_sdram_split_cannot_pass_the_chip(tmp_path: Path) -> None:
    """Um megabyte a mais que o chip é erro: o limite é físico."""
    instructions, data = _doom(61 * MIB, 4 * MIB)
    path = _written(tmp_path, "de0-cv", instructions, data)
    check_in("sdram", _errors(path))


def test_the_sram_is_split_between_data_and_instructions(
    tmp_path: Path,
) -> None:
    """A SRAM da DE2-115 guarda as instruções e os dados, até 2 MiB."""
    instructions, data = _doom(1 * MIB, 1 * MIB)
    path = _written(
        tmp_path,
        "de2-115",
        [instructions[0] | {"type": "sram"}],
        [data[0] | {"type": "sram"}],
    )
    load_platform(path)
    check_equal(_errors(path), "")


def test_the_sram_split_cannot_pass_the_chip(tmp_path: Path) -> None:
    """Instruções e dados que somam mais que os 2 MiB são erro."""
    instructions, data = _doom(2 * MIB, 1 * MIB)
    path = _written(
        tmp_path,
        "de2-115",
        [instructions[0] | {"type": "sram"}],
        [data[0] | {"type": "sram"}],
    )
    check_in("sram", _errors(path))


def test_the_nor_holds_only_instructions(tmp_path: Path) -> None:
    """A NOR de 8 MiB guarda instruções e não aceita dados."""
    path = _written(
        tmp_path,
        "de2-115",
        [_chip("flash", 8 * MIB - 4 * KIB, 0x1000)],
        [_chip("sdram", 64 * MIB, 0x40000000)],
    )
    load_platform(path)
    check_equal(_errors(path), "")
    wrong = _written(
        tmp_path / "data",
        "de2-115",
        [_chip("sdram", 64 * MIB, 0x1000)],
        [_chip("flash", 1 * MIB, 0x40000000)],
    )
    with pytest.raises(ValueError, match=r"memory\.data\.type flash is not"):
        load_platform(wrong)
