"""Testes do modo RGMII do tipo `eth`, com top, clocks e `.sdc`."""

from pathlib import Path

import yaml
from peripherals_support import request

from riscv_tools.board_check import check_platform
from riscv_tools.board_clocks.eth import eth_requests
from riscv_tools.board_generate import Generated, generate
from riscv_tools.memory_map import kinds
from riscv_tools.memory_map.platform_format import normalize


def _generated(tmp_path: Path, kind: str = "eth_rgmii") -> Generated:
    """Gera o exemplo RGMII."""
    return generate(request(tmp_path, kind))


def _text(result: Generated, suffix: str) -> str:
    """Junta as linhas do arquivo gerado que tem o sufixo."""
    name = next(n for n in result.files if n.endswith(suffix))
    return " ".join(result.files[name].split())


def test_the_kind_has_a_mii_and_an_rgmii_entity() -> None:
    """`mode` escolhe a entidade e tem MII como padrão."""
    eth = kinds.EXTERNAL["eth"]
    assert eth.variant_field == "mode"
    mii = eth.variant({"kind": "eth"})
    rgmii = eth.variant({"kind": "eth", "mode": "rgmii"})
    assert mii is not None and rgmii is not None
    assert (mii.entity if mii else "") == "eth"
    assert (rgmii.entity if rgmii else "") == "eth_rgmii_mac"


def test_rgmii_asks_the_pll_for_the_two_transmit_clocks() -> None:
    """125 MHz livre e 125 MHz um quarto de ciclo depois."""
    item = {"name": "E", "kind": "eth", "mode": "rgmii", "base": 0x8000E000}
    asked = eth_requests({"peripherals": [item]})
    assert [a[0] for a in asked] == ["eth_tx", "eth_tx_dly"]
    assert [a[2] for a in asked] == [0, 2000]


def test_an_rgmii_without_the_shift_asks_for_one_clock() -> None:
    """O PHY que atrasa o TXC só precisa do clock livre."""
    item = {
        "name": "E",
        "kind": "eth",
        "mode": "rgmii",
        "shifted_txc": False,
        "base": 0x8000E000,
    }
    asked = eth_requests({"peripherals": [item]})
    assert [a[0] for a in asked] == ["eth_tx"]


def test_mii_asks_for_no_clock() -> None:
    """O exemplo MII mantém o seu plano de clocks."""
    item = {"name": "E", "kind": "eth", "base": 0x8000E000}
    assert not eth_requests({"peripherals": [item]})


def test_the_top_instantiates_the_rgmii_mac(tmp_path: Path) -> None:
    """A entidade, seus generics, os pinos e os dois clocks do PLL."""
    text = _text(_generated(tmp_path), "_top.vhd")
    assert "inst_eth0 : entity work.eth_rgmii_mac" in text
    assert "clock_hz => 50000000" in text
    assert "shifted_txc => true" in text
    assert "i_tx_clk => clk_eth_tx, i_tx_clk_dly => clk_eth_tx_dly" in text
    assert "o_rgmii_txc => ENET1_GTX_CLK" in text
    assert "o_rgmii_txd => ENET1_TX_DATA" in text
    assert "o_rgmii_tx_ctl => ENET1_TX_EN" in text
    assert "i_rgmii_rxc => ENET1_RX_CLK" in text
    assert "i_rgmii_rxd => ENET1_RX_DATA" in text
    assert "i_rgmii_rx_ctl => ENET1_RX_DV" in text
    assert "o_phy_rst_n => ENET1_RST_N" in text
    assert "ENET1_MDIO <= eth0_mdio_out when eth0_mdio_out_oe = '1'" in text
    assert "signal clk_eth_tx, clk_eth_tx_dly : std_logic;" in text
    assert "outclk_4 => clk_eth_tx_dly" in text
    assert "i_mii_" not in text


def test_the_clock_that_delays_is_dropped_when_the_phy_delays(
    tmp_path: Path,
) -> None:
    """Com `shifted_txc` falso o MAC recebe o clock livre duas vezes."""
    req = request(tmp_path, "eth_rgmii")
    req.platform_file.write_text(
        req.platform_file.read_text(encoding="utf-8").replace(
            "shifted_txc: true", "shifted_txc: false"
        ),
        encoding="utf-8",
    )
    text = _text(generate(req), "_top.vhd")
    assert "shifted_txc => false" in text
    assert "i_tx_clk => clk_eth_tx, i_tx_clk_dly => clk_eth_tx" in text
    assert "clk_eth_tx_dly" not in text


def test_the_pll_has_the_125_mhz_outputs(tmp_path: Path) -> None:
    """O PLL gerado produz os dois clocks de transmissão."""
    result = _generated(tmp_path)
    pll = _text(result, "_pll.v")
    assert "outclk_3" in pll
    assert "outclk_4" in pll


def test_the_sdc_makes_the_ethernet_clocks_asynchronous(
    tmp_path: Path,
) -> None:
    """RXC é um clock de entrada e GTX_CLK um clock gerado."""
    sdc = _text(_generated(tmp_path), ".sdc")
    assert "create_clock -name ENET1_RX_CLK -period 8.000" in sdc
    assert "create_generated_clock -name ENET1_GTX_CLK_pin" in sdc
    assert "set_clock_groups -asynchronous" in sdc
    assert "set_false_path -to [get_ports {ENET1_MDC}]" in sdc


def test_the_crossing_bound_ignores_the_ethernet_clocks(
    tmp_path: Path,
) -> None:
    """O limite do núcleo à memória continua o menor período do SoC."""
    sdc = _text(_generated(tmp_path), ".sdc")
    assert "set_max_delay -from $mem_clocks -to $core_clocks 10" in sdc
    assert " 8 " not in sdc.split("set_max_delay")[1][:60]


def test_a_mii_platform_has_no_ethernet_clock(tmp_path: Path) -> None:
    """O exemplo MII não recebe saída do PLL nem restrição."""
    result = generate(request(tmp_path, "eth"))
    assert "clk_eth_tx" not in _text(result, "_top.vhd")
    assert "GTX_CLK" not in _text(result, ".sdc")


def test_a_board_copy_without_gtx_clk_is_refused_for_rgmii(
    tmp_path: Path,
) -> None:
    """A cópia MII do papel não serve a um periférico RGMII."""
    req = request(tmp_path, "eth_rgmii")
    req.platform_file.write_text(
        req.platform_file.read_text(encoding="utf-8").replace(
            "instance: 1, ", "instance: 0, "
        ),
        encoding="utf-8",
    )
    platform = yaml.safe_load(req.platform_file.read_text(encoding="utf-8"))
    normalize(platform, req.platform_file)
    found = check_platform(platform, tmp_path, accept_inferred_pins=True)
    assert any(f.rule == "V24" and "gtx_clk" in str(f) for f in found)
