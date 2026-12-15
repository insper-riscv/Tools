"""`onchip` entre várias memórias de dados e `fetch` na RAM emulada."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from several_support import (
    board_changes,
    generate_project,
    map_problems,
    top_of,
    write_platform,
)
from support import check_equal, check_in, check_not_in

from riscv_tools.memory_map import load_platform
from riscv_tools.memory_map.host_map import memory_keys
from riscv_tools.memory_map.parts import data_parts

KIB = 1024
DATA = 0x40000000
CACHE = {"size_bits": 32768}


def _segment(kind: str, size: str = "64K", **extra: Any) -> dict[str, Any]:
    """Escreve um segmento, `onchip` fora do barramento."""
    return {"type": kind, "size": size, "on_bus": kind != "onchip", **extra}


def _write(tmp_path: Path, data: list[dict[str, Any]], end: int) -> Path:
    """Grava uma plataforma da DE2-115 com os dados pedidos."""
    code = [{"base": 0x1000, "cache": CACHE} | _segment("emulated")]
    data[0] = {"base": DATA} | data[0]
    memory = {"instructions": code, "data": data}
    return write_platform(tmp_path, memory, "de2-115", board_changes(end))


@pytest.mark.parametrize(
    "data",
    [
        [_segment("onchip"), _segment("emulated", cache=CACHE)],
        [_segment("emulated", cache=CACHE), _segment("onchip")],
        [_segment("onchip", fetch=True), _segment("sram", cache=CACHE)],
        [_segment("onchip"), _segment("onchip")],
    ],
)
def test_onchip_sits_behind_the_decoder_of_the_data(
    tmp_path: Path, data: list[dict[str, Any]]
) -> None:
    """O bloco é uma memória sem espera, que a JTAG alcança."""
    path = _write(tmp_path, data, DATA + 128 * KIB)
    check_equal(map_problems(path), "")
    platform = load_platform(path)
    index = next(p.index for p in data_parts(platform) if p.kind == "onchip")
    top = top_of(generate_project(path))
    check_in("entity work.mem_range_decoder", top)
    check_in(f'instance_name => "RM{index}"', top)
    entry = memory_keys(platform)["data_segments"][index]
    check_equal((entry["backend"], entry["name"]), ("ismce", f"RM{index}"))


def test_the_cache_goes_to_the_first_memory_that_is_not_onchip(
    tmp_path: Path,
) -> None:
    """Um `onchip` na frente não declara a cache."""
    data = [_segment("onchip", cache=CACHE), _segment("emulated")]
    path = _write(tmp_path, data, DATA + 128 * KIB)
    with pytest.raises(ValueError, match="segment 1, the first on the bus"):
        load_platform(path)
    data = [_segment("onchip"), _segment("emulated", cache=CACHE)]
    platform = load_platform(_write(tmp_path, data, DATA + 128 * KIB))
    check_equal(platform["memory"]["dcache"]["enabled"], True)


def test_the_fetch_reaches_the_only_emulated_ram(tmp_path: Path) -> None:
    """Um árbitro junta as duas portas sobre o bloco."""
    data = [_segment("emulated", cache=CACHE, fetch=True)]
    path = _write(tmp_path, data, DATA + 64 * KIB)
    check_equal(map_problems(path), "")
    top = top_of(generate_project(path))
    check_in("ram_arbiter_inst : entity work.ram_port_arbiter", top)
    check_in("i_addr => cm_addr", top)
    check_not_in("ri_ready <= '0';", top)
    check_not_in("rf_served", top)


def test_the_fetch_without_icache_is_delayed(tmp_path: Path) -> None:
    """A ponte de busca recebe o dado um ciclo depois do bloco."""
    data = [_segment("emulated", cache=CACHE, fetch=True)]
    path = _write(tmp_path, data, DATA + 64 * KIB)
    platform = yaml.safe_load(path.read_text("utf-8"))
    del platform["memory"]["instructions"][0]["cache"]
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    top = top_of(generate_project(path))
    check_in("o_dmemi_rden => rf_rden", top)
    check_in("ri_rden <= rf_rden and not rf_served;", top)
