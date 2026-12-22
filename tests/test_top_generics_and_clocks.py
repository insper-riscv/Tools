"""Testes dos generics do SoC no topo e dos relógios unidos do PLL."""

from pathlib import Path

from multifpga_support import BOARDS, CHIPS, platform_file

from riscv_tools.board_generate import Generated, GenerateRequest, generate

SWITCH_WINDOWS = """  SWITCHES:
    base: 0xD1000000
    size: 16
  KEYS:
    base: 0xD2000000
    size: 16
"""
FETCH_LINE = "  fetch: {mhz: 76.923077, phase_ps: 0}\n"
CORE_LINE = "  core:  {mhz: 76.923077, phase_ps: 7500}\n"


def _generate(
    tmp_path: Path, old: str = "peripherals:", new: str = "peripherals:"
) -> Generated:
    """Gera a fixture de0-cv com um texto trocado."""
    text = platform_file("de0-cv").read_text(encoding="utf-8")
    assert old in text
    target = tmp_path / "platform.yaml"
    target.write_text(text.replace(old, new), encoding="utf-8")
    return generate(GenerateRequest(target, None, BOARDS, CHIPS, (), True))


def _file(result: Generated, suffix: str) -> str:
    """Dá o texto do arquivo gerado com o sufixo."""
    return next(t for n, t in result.files.items() if n.endswith(suffix))


def test_the_window_tables_are_cast_to_the_interconnect_type(
    tmp_path: Path,
) -> None:
    """O tipo do pacote do mapa não é o que o generic do soc espera."""
    top = " ".join(_file(_generate(tmp_path), "_top.vhd").split())
    assert (
        "periph_bases => work.interconnect_pkg.addr_array_t(PERIPH_BASES)"
        in top
    )
    assert (
        "periph_masks => work.interconnect_pkg.addr_array_t(PERIPH_MASKS)"
        in top
    )


def test_the_plic_sources_have_the_floor_of_the_soc(tmp_path: Path) -> None:
    """O soc pede ao menos 6 fontes, então o topo dá um piso."""
    top = " ".join(_file(_generate(tmp_path), "_top.vhd").split())
    assert (
        "plic_n_sources => work.interconnect_pkg.max_of(6, (0 => "
        "PLIC_N_SOURCES))"
    ) in top


def test_switches_and_keys_need_a_window_in_the_platform(
    tmp_path: Path,
) -> None:
    """A placa tem os pinos, mas sem janela não há papel."""
    top = " ".join(_file(_generate(tmp_path), "_top.vhd").split())
    assert "soc_switches => false" in top
    assert "soc_keys => false" in top
    assert "switches_width => 10" in top
    assert "keys_width => 4" in top
    assert "switches_index" not in top


def test_switches_and_keys_with_a_window_are_wired(tmp_path: Path) -> None:
    """Plataforma que mapeia SWITCHES e KEYS ganha os dois papéis."""
    result = _generate(
        tmp_path, "peripherals:\n", "peripherals:\n" + SWITCH_WINDOWS
    )
    top = " ".join(_file(result, "_top.vhd").split())
    assert "soc_switches => true" in top
    assert "soc_keys => true" in top
    assert "switches_index => SWITCHES_INDEX" in top
    assert "keys_index => KEYS_INDEX" in top


def test_a_merged_pll_output_is_constrained_by_the_kept_node(
    tmp_path: Path,
) -> None:
    """Busca e controlador na mesma taxa e fase são um relógio."""
    result = _generate(
        tmp_path, FETCH_LINE, "  fetch: {mhz: 100, phase_ps: 0}\n"
    )
    sdc = _file(result, ".sdc")
    assert "general[2]" not in sdc
    assert "general[0].gpll" in sdc
    assert "set clk_fetch {pll_inst|altera_pll_i|general[0]" in sdc
    assert "set mem_core_clocks [get_clocks [list $clk_core]]" in sdc
    assert "set_max_delay -from $mem_clocks -to $mem_core_clocks" in sdc


def test_distinct_phases_keep_each_output(tmp_path: Path) -> None:
    """Sem união cada saída mantém o próprio nó."""
    sdc = _file(_generate(tmp_path), ".sdc")
    assert "general[2].gpll" in sdc
    assert "set_max_delay -from $mem_clocks -to $core_clocks" in sdc
    assert sdc.count("mem_core_clocks") == 0
