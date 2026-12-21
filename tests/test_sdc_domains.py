"""Relógios que o PLL une e os grupos assíncronos do `.sdc`."""

import re
from fractions import Fraction

import pytest
from support import check, check_equal, check_in, check_not_in

from riscv_tools.board_clocks import ClockPlan, ClockRole
from riscv_tools.board_ports import Port
from riscv_tools.board_ports.core import PortLink
from riscv_tools.sdc_generator import SdcError, render_sdc

PATTERN = "pll|general[N].gpll|divclk"


def _phy(index: int) -> list[Port]:
    """Dá as duas portas de relógio de um MAC RGMII."""
    owner = f"MAC{index}"
    return [
        Port(name, "eth", way, (), False, link=PortLink(owner=owner, pin=pin))
        for name, way, pin in (
            (f"RXC{index}", "in", "rx_clk"),
            (f"GTX{index}", "out", "gtx_clk"),
        )
    ]


def _sdc(*roles: tuple[str, int, int]) -> str:
    """Gera o `.sdc` de um plano com dois PHYs."""
    clocks = tuple(ClockRole(r, Fraction(m), p) for r, m, p in roles)
    plan = ClockPlan("CLK", Fraction(50), clocks)
    return render_sdc(plan, tuple(_phy(0) + _phy(1)), None, PATTERN)


def _groups(sdc: str) -> list[set[str]]:
    """Dá os relógios de cada `-group` do comando assíncrono."""
    line = next(x for x in sdc.splitlines() if x.startswith("set_clock_g"))
    return [
        set(found.split())
        for found in re.findall(r"-group \[get_clocks \{([^}]*)\}\]", line)
    ]


def _node(index: int) -> str:
    """Dá o nó do PLL de uma saída."""
    return PATTERN.replace("[N]", f"[{index}]")


ETH = (("eth_tx", 125, 0), ("eth_tx_dly", 125, 2000))


@pytest.mark.parametrize("mem", [100, 125])
def test_no_clock_is_in_two_groups(mem: int) -> None:
    """Senão o TimeQuest descarta o comando inteiro."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", mem, 0), *ETH))
    listed = [clock for group in groups for clock in group]
    check_equal(len(listed), len(set(listed)), str(groups))


@pytest.mark.parametrize("mem", [100, 125])
def test_each_receive_clock_is_alone(mem: int) -> None:
    """Recepção e transmissão, ou dois PHYs, não são síncronos."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", mem, 0), *ETH))
    check_in({"RXC0"}, groups)
    check_in({"RXC1"}, groups)


def test_a_merged_transmit_clock_stays_with_the_soc() -> None:
    """O lado de transmissão nunca é cortado do relógio que ele é."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", 125, 0), *ETH))
    check_in({_node(0), _node(1), _node(3), "GTX0_pin", "GTX1_pin"}, groups)


def test_a_distinct_transmit_clock_has_its_own_group() -> None:
    """Com saída própria, o lado de transmissão é assíncrono."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", 100, 0), *ETH))
    check_in({_node(2), _node(3), "GTX0_pin", "GTX1_pin"}, groups)


def test_a_pixel_clock_merged_with_the_core_is_not_a_crossing() -> None:
    """Uma exceção do núcleo para si mesmo tiraria o hold."""
    sdc = _sdc(("core", 25, 0), ("mem", 100, 0), ("pixel", 25, 0))
    check_not_in("video_clocks", sdc)


def test_only_the_distinct_video_clocks_cross() -> None:
    """O relógio serial ainda cruza quando o de pixel é unido."""
    sdc = _sdc(("core", 25, 0), ("pixel", 25, 0), ("pixel_x5", 125, 0))
    check_in("set video_clocks [get_clocks [list $clk_pixel_x5]]", sdc)
    check(_node(2) in sdc)


def test_a_pattern_with_tcl_syntax_never_reaches_the_sdc() -> None:
    """O padrão do nó entra entre chaves, então `}` seria injeção."""
    core = ClockRole("core", Fraction(50), 0)
    plan = ClockPlan("CLK", Fraction(50), (core,))
    with pytest.raises(SdcError, match="only letters"):
        render_sdc(plan, (), None, "a} ; exec id ; set x {")
