"""The `altpll` writer and the equivalence reader."""

from fractions import Fraction

import pytest
from support import check, check_equal, check_in

from riscv_tools.board_clocks import ClockRole
from riscv_tools.board_equivalence import HandWritten, compare
from riscv_tools.board_equivalence.core import pins_of
from riscv_tools.pll_generator import PllError, generate_pll

PLL = {"ip": "altpll", "vco_mhz": [600, 1300], "outputs_max": 5}


def _altpll(core_mhz: int) -> str:
    """Write an `altpll` of one output."""
    role = ClockRole("core", Fraction(core_mhz), 0)
    rendered, _ = generate_pll(
        "pll", Fraction(50), (role,), PLL, "Cyclone IV E"
    )
    return rendered.text


def _pll_of(hand: str, generated: str) -> bool:
    """Tell whether the two PLL texts are reported as equivalent."""
    report = compare(HandWritten("", "", hand), HandWritten("", "", generated))
    return report.section("pll").equivalent


def test_a_different_altpll_frequency_is_reported() -> None:
    """The report no longer finds every `altpll` equivalent."""
    check(not _pll_of(_altpll(50), _altpll(75)))
    check(_pll_of(_altpll(50), _altpll(50)))


def test_the_megawizard_defparam_is_read() -> None:
    """A hand-written file uses `defparam` assignments."""
    hand = (
        "altpll_component.clk0_divide_by = 2,\n"
        "altpll_component.clk0_multiply_by = 3,\n"
        'altpll_component.clk0_phase_shift = "0",\n'
        "altpll_component.inclk0_input_frequency = 20000,\n"
    )
    check(_pll_of(hand, _altpll(75)))


def test_an_unknown_pll_is_not_equivalent() -> None:
    """A text with no recognized output cannot pass."""
    check(not _pll_of("module other; endmodule\n", _altpll(50)))


def test_quoted_names_are_the_same_pins() -> None:
    """A hand-written `.qsf` may quote the signal."""
    bare = (
        "set_location_assignment PIN_A1 -to LED[0]\n"
        'set_instance_assignment -name IO_STANDARD "3.3-V LVTTL" '
        "-to LED[0]\n"
    )
    quoted = bare.replace("LED[0]", '"LED[0]"')
    check_equal(pins_of(quoted), pins_of(bare))


def test_altpll_refuses_more_than_five_outputs() -> None:
    """A family file cannot ask for outputs the primitive lacks."""
    roles = tuple(ClockRole(f"c{i}", Fraction(50), i * 1000) for i in range(6))
    family = {**PLL, "outputs_max": 6}
    with pytest.raises(PllError, match="5 clock outputs") as raised:
        generate_pll("pll", Fraction(50), roles, family, "Cyclone IV E")
    check_in("6", str(raised.value))
