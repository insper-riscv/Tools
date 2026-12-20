"""Testes do backend SDRAM: um controlador para FLASH e RAM."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import platform_file, top_of
from support import check_equal, check_in, check_not_in

from riscv_tools.board_inputs import InputError

MIB = 1 << 20
CACHE = {"size_bits": 32768}


def _segment(kind: str, base: int, size: int, **extra: Any) -> dict[str, Any]:
    """Escreve um segmento. Só `onchip` é lido pela porta do núcleo."""
    return {
        "type": kind,
        "base": base,
        "size": size,
        "on_bus": kind != "onchip",
        **extra,
    }


def _top(
    tmp_path: Path,
    instructions: dict[str, Any],
    data: dict[str, Any],
    board: str = "de0-cv",
    drop: tuple[str, ...] = (),
) -> tuple[str, list[str]]:
    """Gera o topo de uma placa com os segmentos dados.

    Devolve o topo, com os brancos juntados, e os avisos.
    """
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    platform["memory"]["instructions"] = [instructions]
    platform["memory"]["data"] = [data]
    for key in drop:
        platform["peripherals"].pop(key, None)
    irq: dict[str, Any] = platform.get("interrupts") or {}
    if "sources" in irq and drop:
        sources: list[dict[str, Any]] = irq["sources"]
        irq["sources"] = [s for s in sources if s["name"] != "INSTR"]
    return top_of(tmp_path, platform)


def _split(
    tmp_path: Path, flash_mib: int, ram_mib: int, **data: Any
) -> tuple[str, list[str]]:
    """Gera a DE0-CV com FLASH e RAM dividindo a SDRAM."""
    flash = _segment(
        "sdram",
        0x1000,
        flash_mib * MIB - 0x1000,
        offset=0x1000,
        cache=CACHE,
    )
    ram = _segment(
        "sdram",
        0x40000000,
        ram_mib * MIB,
        offset=flash_mib * MIB,
        cache=CACHE,
        **data,
    )
    return _top(tmp_path, flash, ram, drop=("FLASH_CTRL",))


def _count(text: str, needle: str) -> int:
    """Conta as ocorrências de um texto."""
    return text.count(needle)


def test_the_two_regions_share_one_controller(tmp_path: Path) -> None:
    """Um `sdram_ctrl`, um conjunto de pinos, um árbitro e um debug."""
    top, warnings = _split(tmp_path, 32, 32)
    check_equal([w for w in warnings if "no entity" in w], [])
    check_equal(_count(top, "entity work.sdram_ctrl"), 1)
    check_equal(_count(top, "entity work.sdram_arbiter"), 1)
    check_equal(_count(top, "entity work.sdram_dbg_master"), 1)
    check_in("sdram_data_bridge : entity work.sdram_cpu_bridge", top)
    check_in("sdram_instruction_bridge : entity work.sdram_cpu_bridge", top)


def test_the_32_32_split_forces_the_bit_above_the_low_25(
    tmp_path: Path,
) -> None:
    """A FLASH fica na metade baixa do chip e a RAM na alta."""
    top, warnings = _split(tmp_path, 32, 32)
    check_in(
        "rd_addr_c <= rd_addr(31 downto SDRAM_BYTE_BITS) & "
        "std_logic_vector(to_unsigned(1, SDRAM_BYTE_BITS - 25)) & "
        "rd_addr(24 downto 0);",
        top,
    )
    check_in(
        "fl_addr_c <= fl_addr(31 downto SDRAM_BYTE_BITS) & "
        "std_logic_vector(to_unsigned(0, SDRAM_BYTE_BITS - 25)) & "
        "fl_addr(24 downto 0);",
        top,
    )
    check_in("i_addr => rd_addr_c", top)
    check_in("i_addr => ins_addr", top)
    check_equal([w for w in warnings if "adder" in w], [])


def test_the_48_16_split_changes_the_bits_not_the_hardware(
    tmp_path: Path,
) -> None:
    """A FLASH tem 26 bits baixos e a RAM 24, com a constante 3."""
    top, _ = _split(tmp_path, 48, 16)
    check_in("fl_addr(25 downto 0);", top)
    check_in(
        "std_logic_vector(to_unsigned(3, SDRAM_BYTE_BITS - 24)) & "
        "rd_addr(23 downto 0);",
        top,
    )
    check_in("assert 3 < 2 ** (SDRAM_BYTE_BITS - 24)", top)


def test_the_16_48_split_adds_a_constant_to_the_ram_address(
    tmp_path: Path,
) -> None:
    """Offset de RAM que não é múltiplo da janela vira uma soma."""
    top, warnings = _split(tmp_path, 16, 48)
    check_in(
        "rd_addr_c <= rd_addr(31 downto SDRAM_BYTE_BITS) & "
        "std_logic_vector(resize(unsigned(rd_addr(25 downto 0)), "
        "SDRAM_BYTE_BITS) + to_unsigned(16777216, SDRAM_BYTE_BITS));",
        top,
    )
    check_in("fl_addr(23 downto 0);", top)
    check_equal([w for w in warnings if "adder" in w] != [], True)


def test_a_flash_in_the_sdram_has_no_flash_controller(tmp_path: Path) -> None:
    """Sem `flash_loader`, `flash_cmd_port` nem `FLASH_CTRL`."""
    top, _ = _split(tmp_path, 32, 32)
    for name in (
        "flash_loader",
        "flash_cmd_port",
        "flash_chip",
        "flash_jtag_shell",
        "fcmd_valid",
        "soc_flash_ctrl",
        "FLASH_CTRL",
    ):
        check_not_in(name, top)


def test_the_debug_port_holds_the_core_while_the_flash_is_written(
    tmp_path: Path,
) -> None:
    """O nível de `hold` chega ao relógio do núcleo e ao reset."""
    top, _ = _split(tmp_path, 32, 32)
    check_in("o_core_hold => core_hold", top)
    check_in("core_hold_sr <= core_hold_sr(0) & core_hold;", top)
    check_in("flash_halt <= core_hold_sr(1);", top)
    check_in("soc_rst <= rst_sr(1) or flash_halt;", top)


def test_the_reset_button_does_not_restart_the_controller(
    tmp_path: Path,
) -> None:
    """Só o lock do PLL reinicia o controlador da SDRAM."""
    top, _ = _split(tmp_path, 32, 32)
    check_in("rst_mem_async <= not pll_locked;", top)
    check_not_in("rst_mem_async <= (not pll_locked) or reset_active", top)


def test_executing_from_the_ram_is_a_choice_of_the_platform(
    tmp_path: Path,
) -> None:
    """Sem `fetch` a porta de instrução nunca chega à RAM."""
    top, _ = _split(tmp_path, 32, 32)
    check_not_in("flash_arbiter", top)
    check_in("ri_ready <= '0';", top)
    with_fetch, _ = _split(tmp_path, 32, 32, fetch=True)
    check_in("sdram_instruction_mux : entity work.flash_arbiter", with_fetch)
    check_in("i_b_addr => ri_addr_c", with_fetch)
    check_in("o_a_ready => fl_ready", with_fetch)
    check_not_in("ri_ready <= '0';", with_fetch)


def test_the_flash_face_of_the_soc_reaches_the_bridge(tmp_path: Path) -> None:
    """O SoC liga a face `fl_*`, e a ponte responde."""
    top, _ = _split(tmp_path, 32, 32)
    for formal in ("addr", "rden", "line", "advance", "ready", "rdata"):
        check_in(f"imem_{formal} => fl_", top)
    check_in("fl_ready <= ins_ready;", top)
    check_in("fl_busy <= fl_rden and not fl_ready;", top)


def test_a_instructions_in_the_chip_with_the_data_on_the_core_port(
    tmp_path: Path,
) -> None:
    """Opção c, com os dados no FPGA e só a ponte de instrução."""
    flash = _segment("sdram", 0x1000, 8 * MIB - 0x1000, cache=CACHE)
    ram = _segment("emulated", 0x40000000, 64 * 1024, cache=CACHE)
    ram["latency"] = {"first": 2, "next": 1}
    top, _ = _top(tmp_path, flash, ram, drop=("FLASH_CTRL",))
    check_equal(_count(top, "entity work.sdram_ctrl"), 1)
    check_in("sdram_instruction_bridge", top)
    check_not_in("sdram_data_bridge", top)
    check_in("a_req <= '0';", top)
    check_in("ram_port_inst : entity work.onchip_ram_port", top)
    check_equal(_count(top, "ri_ready <= '0';"), 1)


def test_option_a_the_instructions_in_the_fpga_and_the_data_in_the_sdram(
    tmp_path: Path,
) -> None:
    """A memória de instrução fica na porta do núcleo, sem FLASH."""
    flash = _segment("onchip", 0x1000, 252 * 1024)
    ram = _segment("sdram", 0x40000000, 64 * MIB, cache=CACHE)
    top, _ = _top(tmp_path, flash, ram, drop=("FLASH_CTRL",))
    check_in("sdram_data_bridge", top)
    check_not_in("sdram_instruction_bridge", top)
    check_in("i_req <= '0';", top)
    check_not_in("core_hold", top)
    check_not_in("o_imem_addr =>", top)
    check_in("instr_on_bus => false", top)


def test_option_b_the_instructions_emulated_and_the_data_in_the_sdram(
    tmp_path: Path,
) -> None:
    """A FLASH emulada mantém a memória e o carregador."""
    flash = _segment(
        "emulated",
        0x1000,
        252 * 1024,
        latency={"first": 24, "next": 4},
        sector_bytes=4096,
        cache=CACHE,
    )
    ram = _segment("sdram", 0x40000000, 64 * MIB, cache=CACHE)
    top, _ = _top(tmp_path, flash, ram)
    check_in("flash_chip_inst : entity work.flash_chip", top)
    check_in("flash_loader_inst : entity work.flash_loader", top)
    check_equal(_count(top, "entity work.sdram_ctrl"), 1)
    check_not_in("sdram_instruction_bridge", top)
    check_in("instr_on_bus => true", top)


def test_option_d_the_instructions_in_a_real_nor_chip(tmp_path: Path) -> None:
    """A NOR mantém o controlador ao lado da SDRAM dos dados."""
    flash = _segment("flash", 0x1000, 1024 * 1024, cache=CACHE)
    ram = _segment("sdram", 0x40000000, 128 * MIB, cache=CACHE)
    top, _ = _top(tmp_path, flash, ram, board="de2-115")
    check_in("nor_ctrl_inst : entity work.nor_flash_ctrl", top)
    check_equal(_count(top, "entity work.sdram_ctrl"), 1)
    check_in("sdram_data_bridge", top)
    check_not_in("sdram_instruction_bridge", top)
    check_not_in("core_hold", top)
    check_in("o_imem_addr => fx_addr", top)


def test_option_d_with_the_data_in_the_sram(tmp_path: Path) -> None:
    """A NOR e a SRAM, sem nenhum controlador de SDRAM."""
    flash = _segment("flash", 0x1000, 1024 * 1024, cache=CACHE)
    ram = _segment("sram", 0x40000000, 2 * MIB, cache=CACHE)
    top, _ = _top(tmp_path, flash, ram, board="de2-115")
    check_in("nor_ctrl_inst : entity work.nor_flash_ctrl", top)
    check_in("sram_ctrl_inst : entity work.sram_ctrl", top)
    check_not_in("sdram_ctrl", top)


@pytest.mark.parametrize("fetch", [False, True])
def test_a_platform_without_offset_keeps_the_address(
    tmp_path: Path, fetch: bool
) -> None:
    """A DE2-115 de hoje, com o endereço do SoC indo à ponte."""
    flash = _segment("flash", 0x1000, 1024 * 1024, cache=CACHE)
    ram = _segment("sdram", 0x40000000, 128 * MIB, cache=CACHE, fetch=fetch)
    top, _ = _top(tmp_path, flash, ram, board="de2-115")
    check_in("rd_addr_c <= rd_addr;", top)
    check_equal("SDRAM_BYTE_BITS - " in top, False)
    check_equal("sdram_instruction_bridge" in top, fetch)


def _with_mem_clock(tmp_path: Path, **mem: Any) -> str:
    """Gera o topo da DE0-CV com a entrada `clocks.mem` dada."""
    platform = yaml.safe_load(platform_file("de0-cv").read_text("utf-8"))
    platform["clocks"]["core"] = {"mhz": 100}
    platform["clocks"].pop("fetch", None)
    platform["clocks"]["mem"] = mem
    return top_of(tmp_path, platform)[0]


def test_cas_latency_two_reaches_the_controller(tmp_path: Path) -> None:
    """Latência CAS 2 em 7500 ps define o generic do controlador."""
    top = _with_mem_clock(
        tmp_path, mhz=133.333333, cas_latency=2, pin_phase_ps=3750
    )
    check_in("tck_ps => 7500, cas_ck => 2,", top)


@pytest.mark.parametrize("extra", [{}, {"cas_latency": 3}])
def test_the_default_cas_latency_adds_no_generic(
    tmp_path: Path, extra: dict[str, int]
) -> None:
    """Sem latência 2 o topo é o mesmo de antes."""
    top = _with_mem_clock(tmp_path, mhz=100, **extra)
    check_not_in("cas_ck", top)


@pytest.mark.parametrize(
    ("mem", "message"),
    [
        ({"mhz": 142.857142857, "cas_latency": 2}, "shorter than chip"),
        ({"mhz": 100, "cas_latency": 4}, "only 2 or 3"),
    ],
)
def test_a_cas_latency_the_chip_cannot_do_is_refused(
    tmp_path: Path, mem: dict[str, Any], message: str
) -> None:
    """Uma latência fora dos limites do catálogo é um erro."""
    with pytest.raises(InputError, match=message):
        _with_mem_clock(tmp_path, **mem)
