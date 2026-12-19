"""Clocks the PLL merges and the asynchronous groups of the `.sdc`."""

import re
from fractions import Fraction

import pytest
from support import check, check_equal, check_in, check_not_in

from riscv_tools.board_clocks import ClockPlan, ClockRole
from riscv_tools.board_ports import Port
from riscv_tools.board_ports.core import PortLink
from riscv_tools.sdc_generator import render_sdc

PATTERN = "pll|general[N].gpll|divclk"


def _phy(index: int) -> list[Port]:
    """Give the two clock ports of one RGMII MAC."""
    owner = f"MAC{index}"
    return [
        Port(name, "eth", way, (), False, link=PortLink(owner=owner, pin=pin))
        for name, way, pin in (
            (f"RXC{index}", "in", "rx_clk"),
            (f"GTX{index}", "out", "gtx_clk"),
        )
    ]


def _sdc(*roles: tuple[str, int, int]) -> str:
    """Render the `.sdc` of a plan with two PHYs."""
    clocks = tuple(ClockRole(r, Fraction(m), p) for r, m, p in roles)
    plan = ClockPlan("CLK", Fraction(50), clocks)
    return render_sdc(plan, tuple(_phy(0) + _phy(1)), None, PATTERN)


def _groups(sdc: str) -> list[set[str]]:
    """Give the clocks of each `-group` of the asynchronous command."""
    line = next(x for x in sdc.splitlines() if x.startswith("set_clock_g"))
    return [
        set(found.split())
        for found in re.findall(r"-group \[get_clocks \{([^}]*)\}\]", line)
    ]


def _node(index: int) -> str:
    """Give the PLL node of an output."""
    return PATTERN.replace("[N]", f"[{index}]")


ETH = (("eth_tx", 125, 0), ("eth_tx_dly", 125, 2000))


@pytest.mark.parametrize("mem", [100, 125])
def test_no_clock_is_in_two_groups(mem: int) -> None:
    """The TimeQuest drops the whole command otherwise."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", mem, 0), *ETH))
    listed = [clock for group in groups for clock in group]
    check_equal(len(listed), len(set(listed)), str(groups))


@pytest.mark.parametrize("mem", [100, 125])
def test_each_receive_clock_is_alone(mem: int) -> None:
    """Receive and transmit, or two PHYs, are not synchronous."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", mem, 0), *ETH))
    check_in({"RXC0"}, groups)
    check_in({"RXC1"}, groups)


def test_a_merged_transmit_clock_stays_with_the_soc() -> None:
    """The transmit side is never cut from the clock it is."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", 125, 0), *ETH))
    check_in({_node(0), _node(1), _node(3), "GTX0_pin", "GTX1_pin"}, groups)


def test_a_distinct_transmit_clock_has_its_own_group() -> None:
    """With its own output, the transmit side is asynchronous."""
    groups = _groups(_sdc(("core", 25, 0), ("mem", 100, 0), *ETH))
    check_in({_node(2), _node(3), "GTX0_pin", "GTX1_pin"}, groups)


def test_a_pixel_clock_merged_with_the_core_is_not_a_crossing() -> None:
    """An exception from the core to itself would drop its hold."""
    sdc = _sdc(("core", 25, 0), ("mem", 100, 0), ("pixel", 25, 0))
    check_not_in("video_clocks", sdc)


def test_only_the_distinct_video_clocks_cross() -> None:
    """The serial clock still crosses when the pixel one is merged."""
    sdc = _sdc(("core", 25, 0), ("pixel", 25, 0), ("pixel_x5", 125, 0))
    check_in("set video_clocks [get_clocks [list $clk_pixel_x5]]", sdc)
    check(_node(2) in sdc)
