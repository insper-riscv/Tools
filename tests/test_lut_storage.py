"""Testes da memória emulada em lógica (`storage: lut`)."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import BOARDS, CHIPS, platform_file
from several_support import generate_project as generated
from several_support import top_of, without_flash
from support import check_equal, check_in, check_not_in

from riscv_tools import board_check, fit_estimate, ram_target
from riscv_tools.board_generate.project import targets_of
from riscv_tools.board_schema import Catalog
from riscv_tools.board_schema.platform_fields import read_platform_file
from riscv_tools.memory_map import (
    config_from_platform,
    load_platform,
    validate_platform,
)
from riscv_tools.memory_map.storage import LutMemory, lut_memories

KIB = 1024
CACHE = {"size_bits": 4096}


def segment(kind: str, size: str, **extra: Any) -> dict[str, Any]:
    """Escreve um segmento no barramento."""
    return {"type": kind, "size": size, "on_bus": True, **extra}


def first(size: str, **extra: Any) -> dict[str, Any]:
    """Escreve o primeiro segmento de instruções, com a cache."""
    return segment("emulated", size, cache=CACHE, **extra)


def data_of(size: str = "4K", **extra: Any) -> dict[str, Any]:
    """Escreve a memória de dados emulada."""
    return segment("emulated", size, base=0x40000000, cache=CACHE, **extra)


def written(
    folder: Path,
    board: str,
    instructions: list[dict[str, Any]],
    data: dict[str, Any],
) -> Path:
    """Grava uma plataforma de placa com as memórias dadas."""
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    platform["memory"]["instructions"] = instructions
    platform["memory"]["data"] = [data]
    platform["reserved"] = {
        "tohost": {"base": 0x40000FE8, "size": 8},
        "fromhost": {"base": 0x40000FF0, "size": 8},
    }
    without_flash(platform)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "platform.yaml"
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return path


def lut_pair() -> list[dict[str, Any]]:
    """Duas memórias de instrução em lógica."""
    return [
        first("4K", storage="lut"),
        segment("emulated", "4K", storage="lut"),
    ]


def findings(path: Path) -> str:
    """Junta as mensagens do validador e do cabimento."""
    found = board_check.check_platform(
        read_platform_file(path), path.parent, catalog=Catalog(BOARDS, CHIPS)
    )
    return " | ".join(str(item) for item in found)


@pytest.mark.parametrize(
    ("wrong", "message"),
    [
        (segment("sdram", "4K", storage="lut"), "only valid with type"),
        (segment("emulated", "4K", storage="flop"), "must be one of"),
    ],
)
def test_a_wrong_storage_is_refused(
    tmp_path: Path, wrong: dict[str, Any], message: str
) -> None:
    """`storage` só vale em `emulated` e com um dos dois valores."""
    path = written(tmp_path, "de2-115", [first("64K"), wrong], data_of())
    with pytest.raises(ValueError, match=message):
        load_platform(path)


def test_block_written_out_generates_what_omitting_it_does(
    tmp_path: Path,
) -> None:
    """`storage: block` não muda nenhum arquivo do projeto."""
    plain = written(tmp_path / "a", "de0-cv", [first("60K")], data_of())
    spelled = written(
        tmp_path / "b",
        "de0-cv",
        [first("60K", storage="block")],
        data_of(storage="block"),
    )
    check_equal(generated(spelled).files, generated(plain).files)
    check_not_in("lut_ram", top_of(generated(plain)))
    check_equal(targets_of(plain, ("soc",)), ["soc"])


def test_the_top_keeps_the_memories_in_logic(tmp_path: Path) -> None:
    """Cada face troca só o armazenamento pela `lut_ram`."""
    path = written(tmp_path, "de0-cv", lut_pair(), data_of(storage="lut"))
    top = top_of(generated(path))
    check_in("entity work.lut_flash", top)
    check_in('ram_style => "MLAB, no_rw_check"', top)
    check_in('operation_mode => "ROM"', top)
    check_in('init_file => "./init_flash1.mif"', top)
    check_in('byte_lanes => 4, ram_style => "MLAB, no_rw_check"', top)
    for gone in ("work.flash ", "work.block_ram", "work.ram "):
        check_not_in(gone, top)
    check_equal(
        targets_of(path, ("soc",)),
        ["soc", "Memory/lut_ram", "Memory/lut_flash"],
    )


def test_a_family_without_mlab_uses_registers_for_the_data(
    tmp_path: Path,
) -> None:
    """Na Cyclone IV E a RAM em lógica usa registradores."""
    path = written(tmp_path, "de2-115", [first("60K")], data_of(storage="lut"))
    check_in('ram_style => "logic"', top_of(generated(path)))
    found = findings(path)
    check_in("W memory.data storage lut cannot be reached", found)
    check_not_in("E memory", found)


def test_the_first_memory_in_logic_without_mlab_is_two_roms(
    tmp_path: Path,
) -> None:
    """Sem MLAB a primeira memória são duas ROMs, e não é recusada."""
    path = written(
        tmp_path, "de2-115", [first("4K", storage="lut")], data_of()
    )
    found = findings(path)
    check_in("W memory.instructions storage lut in the first memory", found)
    check_in("two ROMs", found)
    check_not_in("E memory", found)
    top = top_of(generated(path))
    check_in("entity work.lut_flash", top)
    check_in('ram_style => "logic"', top)


def test_the_memories_in_logic_are_listed(tmp_path: Path) -> None:
    """Cada uma ocupa o armazenamento dela."""
    path = written(tmp_path, "de0-cv", lut_pair(), data_of(storage="lut"))
    check_equal(
        lut_memories(load_platform(path)),
        [
            LutMemory("loaded", 4 * KIB),
            LutMemory("instr", 4 * KIB),
            LutMemory("data", 4 * KIB),
        ],
    )


def test_more_mlab_than_the_board_has_is_refused(tmp_path: Path) -> None:
    """A memória com escrita de 4 KiB e a de 16 KiB passam dos MLAB."""
    path = written(
        tmp_path,
        "de0-cv",
        [first("4K", storage="lut")],
        data_of("16K", storage="lut"),
    )
    check_in("MLAB blocks above the 425", findings(path))


def test_a_lut_memory_takes_logic_and_no_block() -> None:
    """A estimativa conta a lógica e o limite vale sem tabela."""
    capacity = fit_estimate.Capacity("le", 1000, 100, 9216, 4, 4, None)
    spec = fit_estimate.ProfileSpec(
        memories=fit_estimate.MemorySpec(
            lut_memories=(LutMemory("data", 4 * KIB),)
        )
    )
    result = fit_estimate.estimate(
        spec, fit_estimate.empty_table("fam", "le"), capacity, "x"
    )
    check_equal(result.blocks, 0)
    check_equal([f.code for f in result.findings], ["V12", "V18"])


def test_words_of_32_bits_use_part_of_each_block() -> None:
    """256 KiB de dados são 256 blocos M10K, como no Quartus."""
    spec = fit_estimate.ProfileSpec(
        memories=fit_estimate.MemorySpec(word_bytes=(256 * KIB,))
    )
    check_equal(fit_estimate.blocks_needed(spec, 10240), 256)


def test_jtag_does_not_reach_a_data_memory_in_logic(tmp_path: Path) -> None:
    """A configuração diz, e o acesso à RAM recusa."""
    path = written(tmp_path, "de0-cv", [first("60K")], data_of(storage="lut"))
    document = yaml.safe_load(path.read_text("utf-8"))
    document["config"] = {"instr": "INSTR", "data": "DATA"}
    path.write_text(yaml.safe_dump(document, sort_keys=False), "utf-8")
    memory = config_from_platform(path)["memory"]
    check_equal(memory["data_storage"], "lut")
    with pytest.raises(ValueError, match="kept in logic"):
        ram_target.target_from_config({"memory": memory, "quartus": {}})


def test_an_asic_has_no_memory_in_logic(tmp_path: Path) -> None:
    """No ASIC as memórias são macros."""
    path = written(tmp_path, "de2-115", [first("60K")], data_of(storage="lut"))
    document = yaml.safe_load(path.read_text("utf-8"))
    document["target"] = "asic"
    path.write_text(yaml.safe_dump(document, sort_keys=False), "utf-8")
    found = validate_platform(load_platform(path))
    check_in("remove storage: lut", " | ".join(str(p) for p in found))
