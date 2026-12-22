"""Testes do board_generate e dos geradores que ele compõe."""

from pathlib import Path

import pytest
from multifpga_support import BOARD_NAMES, generated
from support import (
    ghdl_syntax_errors,
)

from riscv_tools.board_generate import write_project

CYCLONE_V = ("de0-cv", "de10-nano")
ALTPLL_BOARDS = ("de2-115", "de0-nano", "de10-lite", "mkr-vidor-4000")


def _top(name: str) -> str:
    """Devolve o topo gerado de uma placa."""
    files = generated(name).files
    return next(t for n, t in files.items() if n.endswith("_top.vhd"))


def test_the_de0_cv_project_has_every_file() -> None:
    """Topo, PLL, SDC, projeto e pacote do chip são produzidos."""
    result = generated("de0-cv")
    assert sorted(result.files) == (
        [
            "chip_is42s16320d_7_pkg.vhd",
            "de0_cv_de0_cv.qpf",
            "de0_cv_de0_cv.qsf",
            "de0_cv_de0_cv.sdc",
            "de0_cv_de0_cv_pll.v",
            "de0_cv_de0_cv_top.vhd",
        ]
    )
    assert result.folder == "de0-cv-de0-cv"
    assert not result.warnings


def test_the_qsf_lists_family_device_and_generated_sources() -> None:
    """O projeto traz texto da família, dispositivo e arquivos."""
    qsf = generated("de0-cv").files["de0_cv_de0_cv.qsf"]
    assert 'FAMILY "Cyclone V"' in qsf
    assert "DEVICE 5CEBA4F23C7" in qsf
    assert "TOP_LEVEL_ENTITY de0_cv_de0_cv_top" in qsf
    assert "SDC_FILE de0_cv_de0_cv.sdc" in qsf
    assert "VERILOG_FILE de0_cv_de0_cv_pll.v" in qsf
    assert "VHDL_FILE chip_is42s16320d_7_pkg.vhd" in qsf
    assert "PLL_COMPENSATION_MODE DIRECT" in qsf


def test_the_top_uses_the_real_entities_of_the_soc_and_memory() -> None:
    """O topo da DE0-CV liga o soc e os backends do Memory por nome."""
    top = _top("de0-cv")
    for fragment in (
        "entity de0_cv_de0_cv_top is",
        "use work.de0_cv_map_pkg.all;",
        "component de0_cv_de0_cv_pll is",
        "pll_inst : de0_cv_de0_cv_pll",
        "soc_inst : entity work.soc",
        "boot_inst : entity work.boot_memory",
        "if_addr(log2_exact(BOOT_MEMORY_SIZE_BYTES) - 3 downto 0)",
        "flash_chip_inst : entity work.flash_chip",
        "first_latency => 24, next_latency => 4",
        "flash_loader_inst : entity work.flash_loader",
        "flash_jtag_inst : entity work.flash_jtag_shell",
        "sdram_data_bridge : entity work.sdram_cpu_bridge",
        "sdram_arbiter_inst : entity work.sdram_arbiter",
        "sdram_ctrl_inst : entity work.sdram_ctrl",
        "work.chip_is42s16320d_7_pkg.T_INIT_PS, 10000",
        "dq_tri : entity work.tristate_buffer_1bit",
        "o_d => DRAM_DQ(i)",
        "HEX5 <= display_hex(41 downto 35);",
        "display_vjtag : entity work.virtual_jtag",
        "instance_index => 2",
        "i_display_tck => display_tck",
        "o_display_fail => display_fail",
        "LEDR <= (0 => display_fail, others => '0');",
        "reset_active <= not FPGA_RESET_N;",
        "DRAM_CLK <= clk_mem_pin;",
        "DRAM_LDQM <= dqm(0);",
        "io_switches => SW",
        "i_uart_tck => uart_tck",
        "instance_index => 1",
        "soc_rst <= rst_sr(1) or flash_halt;",
        "HPM_COUNTERS : natural range 0 to 29 := 29;",
    ):
        assert fragment in " ".join(top.split())
    assert "0x" not in top


def test_the_soc_generics_come_from_the_map_package() -> None:
    """Mapa, caches e extensões são constantes de pacote."""
    top = " ".join(_top("de0-cv").split())
    for fragment in (
        "boot_memory_size_bytes => BOOT_MEMORY_SIZE_BYTES",
        "instr_end_kib => INSTR_END_KIB",
        "mem_l1i_size_bits => MEM_L1I_SIZE_BITS",
        "cache_window_bits => MEM_L1I_WINDOW_BITS",
        "periph_count => PERIPH_COUNT",
        "periph_bases => work.interconnect_pkg.addr_array_t(PERIPH_BASES)",
        "periph_masks => work.interconnect_pkg.addr_array_t(PERIPH_MASKS)",
        "clint_index => CLINT_INDEX",
        "plic_index => PLIC_INDEX",
        "hpm_counters => HPM_COUNTERS",
        "clint_tick_cycles => CLINT_TICK_CYCLES",
        "plic_n_sources => work.interconnect_pkg.max_of(6, (0 => "
        "PLIC_N_SOURCES))",
        "plic_addr_width => PLIC_ADDR_WIDTH",
        "soc_switches => false",
        "soc_keys => false",
        "display_active_low => true",
        "display_digits => 6",
        "uart_jtag_index => UART_INDEX",
        "display_index => DISPLAY_INDEX",
    ):
        assert fragment in top
    for gone in ("clint_id", "plic_id", "uart_jtag_id", "ext_base_kib"):
        assert gone not in top
    assert "periph_base_kib" not in top


def test_the_soc_generics_leave_the_isa_to_the_config_package() -> None:
    """Nenhum generic de ISA passa, pois o soc lê o `config_pkg`."""
    top = " ".join(_top("de0-cv").split()).replace(" => ", "=>")
    for name in (
        "isa_m",
        "isa_zmmul",
        "rve",
        "isa_zicsr",
        "isa_zicntr",
        "isa_zihpm",
        "priv_m_interrupts",
        "isa_sscofpmf",
        "isa_zifencei",
        "isa_zicond",
        "isa_zimop",
        "isa_zihintntl",
        "isa_zihintpause",
        "isa_zicclsm",
        "mem_l1d",
        "priv_access_faults",
    ):
        assert f"{name}=>" not in top


def test_the_de0_cv_top_keeps_the_timing_cuts_and_the_update_path() -> None:
    """O topo da placa pede ao soc os cortes do topo feito à mão."""
    top = " ".join(_top("de0-cv").split())
    for fragment in (
        "registered_irqs => true",
        "strict_periph => STRICT_PERIPH",
        "fast_mem_l1i_select => true",
        "mem_l1d_bypass => true, mem_l1d_bypass_page => DATA_LAST_PAGE",
        "soc_flash_ctrl => true, flash_ctrl_index => FLASH_CTRL_INDEX",
        "o_flash_cmd_valid => fcmd_valid",
        "i_inval_valid => fcmd_inval_valid",
        "flash_cmd_inst : entity work.flash_cmd_port",
        "sector_bytes => 4096",
        "i_address_b => st_address_b",
        "st_wren_b <= ld_wren_b when flash_halt = '1' else fcmd_b_we;",
    ):
        assert fragment in top


def test_a_flash_without_the_update_controller_has_no_command_chip() -> None:
    """Só uma plataforma com FLASH_CTRL recebe o chip de comandos."""
    top = " ".join(_top("de10-nano").split())
    assert "flash_cmd_port" not in top
    assert "soc_flash_ctrl" not in top
    assert "i_address_b => ld_address_b" in top


def test_a_platform_without_interrupts_never_reads_the_plic_package() -> None:
    """As constantes do PLIC e do CLINT saem sempre, como literais."""
    top = " ".join(_top("de10-nano").split())
    assert "plic_n_sources => 6" in top
    assert "plic_addr_width => 20" in top
    assert "clint_tick_cycles => 1" in top
    assert "PLIC_" not in top
    assert "IRQ_" not in top


def test_an_emulated_ram_gets_the_block_backend() -> None:
    """A RAM emulada é a porta on-chip sobre uma RAM de bloco."""
    top = " ".join(_top("de10-nano").split())
    assert "ram_port_inst : entity work.onchip_ram_port" in top
    assert "ram_store_inst : entity work.ram" in top
    assert "flash_chip_inst : entity work.flash_chip" in top


def test_the_de2_115_gets_the_nor_and_the_32_bit_sdram_backends() -> None:
    """O controlador da NOR e a SDRAM de 32 bits são instanciados."""
    result = generated("de2-115")
    assert not [w for w in result.warnings if "clk_phase_ps" not in w]
    top = " ".join(_top("de2-115").split())
    assert "nor_ctrl_inst : entity work.nor_flash_ctrl" in top
    assert "sdram_ctrl_inst : entity work.sdram_ctrl" in top
    assert "constant SDRAM_DQ : natural := 32;" in top
    assert "dq_width => SDRAM_DQ" in top
    assert "generic map (addr_bits => SDRAM_ADDR_BITS)" in top
    assert "DRAM_DQM <= dqm;" in top
    assert "signal dqm : std_logic_vector(4 - 1 downto 0);" in top


def test_the_nor_backend_subtracts_the_start_of_the_flash_region() -> None:
    """O SoC fala em endereços absolutos e o chip em deslocamentos."""
    top = " ".join(_top("de2-115").split())
    assert "nor_rd_addr <= std_logic_vector(unsigned(fx_addr) - " in top
    assert "nor_cmd_addr <= std_logic_vector(unsigned(fcmd_addr) - " in top
    assert (
        "base_addr => std_logic_vector(to_unsigned(INSTR_BASE_KIB * 1024"
        in top
    )
    assert "o_imem_addr => fx_addr" in top
    assert "o_imem_addr => fl_addr" not in top


def test_the_nor_pins_are_free_of_timing_requirements() -> None:
    """O controlador conta os ciclos do chip, daí os false paths."""
    sdc = next(
        t for n, t in generated("de2-115").files.items() if n.endswith(".sdc")
    )
    assert "set_false_path -from [get_ports {FL_DQ[*]}]" in sdc
    assert "set_false_path -from [get_ports {FL_RY}]" in sdc
    assert "set_false_path -to   [get_ports {FL_ADDR[*]}]" in sdc


def test_the_chip_package_of_the_nor_has_its_size() -> None:
    """O pacote da NOR traz o tamanho que o controlador recebe."""
    pkg = generated("de2-115").files["chip_s29gl064n90_pkg.vhd"]
    assert "constant SIZE_BYTES : natural := 8388608;" in pkg


def test_the_top_is_valid_vhdl_syntax(tmp_path: Path) -> None:
    """O GHDL aceita a sintaxe de todo topo gerado."""
    for name in BOARD_NAMES:
        source = tmp_path / f"{name}_top.vhd"
        source.write_text(_top(name))
        assert ghdl_syntax_errors(source) == [], name


@pytest.mark.parametrize("board", CYCLONE_V)
def test_cyclone_v_boards_generate_with_altera_pll(board: str) -> None:
    """As duas placas Cyclone V usam a primitiva altera_pll."""
    result = generated(board)
    pll = next(t for n, t in result.files.items() if n.endswith("_pll.v"))
    assert "altera_pll #(" in pll


@pytest.mark.parametrize("board", ALTPLL_BOARDS)
def test_the_other_four_boards_generate_with_altpll(board: str) -> None:
    """As quatro placas altpll geram um projeto inteiro."""
    result = generated(board)
    pll = next(t for n, t in result.files.items() if n.endswith("_pll.v"))
    assert "altpll #(" in pll
    qsf = next(t for n, t in result.files.items() if n.endswith(".qsf"))
    assert "set_location_assignment" in qsf
    sdc = next(t for n, t in result.files.items() if n.endswith(".sdc"))
    assert "derive_pll_clocks" in sdc
    assert "altpll_component" in pll


def test_the_de2_115_uses_a_burst_of_one_and_its_flash_chip() -> None:
    """Dois chips x16 fazem 32 bits; a NOR tem o próprio pacote."""
    result = generated("de2-115")
    assert '"0000000110000"' in result.files["chip_is42s16320b_7_pkg.vhd"]
    assert "chip_s29gl064n90_pkg.vhd" in result.files


def test_the_de0_cv_needs_no_inferred_pin() -> None:
    """Os pinos que o topo da DE0-CV usa estão todos confirmados."""
    result = generated("de0-cv", accept=False)
    assert result.files


def test_the_files_are_written_under_the_project_folder(
    tmp_path: Path,
) -> None:
    """O write_project cria `<platform>-<board>` sob a saída."""
    folder = write_project(tmp_path, generated("de0-cv"))
    assert folder == tmp_path / "de0-cv-de0-cv"
    assert (folder / "de0_cv_de0_cv.sdc").is_file()


def test_the_generation_is_deterministic() -> None:
    """Duas execuções dão o mesmo texto."""
    assert generated("de0-cv").files == generated("de0-cv").files


def test_only_the_cyclone_v_projects_keep_the_slew_rate() -> None:
    """Só as famílias Cyclone V mantêm o `SLEW_RATE`."""
    for name, slew in (
        ("de10-lite", False),
        ("de0-cv", True),
        ("de2-115", False),
    ):
        files = generated(name).files
        qsf = next(t for n, t in files.items() if n.endswith(".qsf"))
        assert "CURRENT_STRENGTH_NEW DEFAULT" in qsf
        assert ("SLEW_RATE 1" in qsf) == slew


def test_the_family_assignments_go_to_the_qsf() -> None:
    """As linhas `qsf` da família MAX 10 só vão aos projetos dela."""
    line = "INTERNAL_FLASH_UPDATE_MODE SINGLE_IMAGE_WITH_ERAM"
    for name, expected in (("de10-lite", True), ("de0-cv", False)):
        files = generated(name).files
        qsf = next(t for n, t in files.items() if n.endswith(".qsf"))
        assert (line in qsf) == expected
