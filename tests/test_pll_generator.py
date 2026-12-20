"""Testes do pll_generator."""

from fractions import Fraction

import pytest
from multifpga_support import inputs_of
from support import check, check_equal, check_in

from riscv_tools.board_clocks import ClockRole, clock_plan
from riscv_tools.pll_generator import (
    PllError,
    PllIpPendingError,
    PllSolution,
    RenderedPll,
    generate_pll,
    register_renderer,
    renderer_for,
    solve,
)
from riscv_tools.pll_generator import core as pll_core

CYCLONE_V = {"ip": "altera_pll", "vco_mhz": [600, 1600], "outputs_max": 5}


def _de0_cv() -> tuple[Fraction, tuple[ClockRole, ...]]:
    """Dá a referência e os relógios da fixture da DE0-CV."""
    plan = clock_plan(inputs_of("de0-cv"))
    return plan.reference_mhz, plan.roles


def test_the_de0_cv_clocks_solve_to_the_1000_mhz_vco() -> None:
    """O menor VCO com passos de fase exatos é o de 1000 MHz de hoje."""
    reference, roles = _de0_cv()
    solution = solve(reference, roles, CYCLONE_V)
    check_equal(solution.vco_mhz, 1000)
    check_equal((solution.n, solution.m), (1, 20))
    check_equal([o.divider for o in solution.outputs], [10, 10, 13, 13])


def test_the_text_has_the_parameters_of_the_handwritten_pll() -> None:
    """Frequências, fases e ordem das saídas do sdram_platform_pll.v."""
    reference, roles = _de0_cv()
    rendered, _ = generate_pll(
        "pll_x", reference, roles, CYCLONE_V, "Cyclone V"
    )
    text = rendered.text
    for fragment in (
        '.reference_clock_frequency("50.000000 MHz")',
        '.output_clock_frequency0("100.000000 MHz")',
        '.phase_shift1("4000 ps")',
        '.output_clock_frequency2("76.923077 MHz")',
        '.output_clock_frequency3("76.923077 MHz")',
        '.phase_shift3("7500 ps")',
        ".number_of_clocks(4)",
        "module pll_x (",
    ):
        check_in(fragment, text)
    check_equal(len(rendered.qsf_lines), 3)
    check_in("*pll_x*", rendered.qsf_lines[0])


def test_a_phase_off_the_vco_step_is_refused() -> None:
    """V7: nenhum VCO faz de 8301 ps um passo exato."""
    reference, roles = _de0_cv()
    bad = (*roles[:3], ClockRole("core", roles[3].mhz, 8301))
    with pytest.raises(PllError, match="no VCO"):
        solve(reference, bad, CYCLONE_V)


def test_a_frequency_without_an_integer_divider_is_refused() -> None:
    """Um relógio de 1 MHz pede divisor acima de 511 em qualquer VCO."""
    reference, _ = _de0_cv()
    with pytest.raises(PllError, match="integer dividers"):
        solve(reference, (ClockRole("core", Fraction(1), 0),), CYCLONE_V)


def test_more_outputs_than_the_family_gives_are_refused() -> None:
    """V15: o limite de saídas da família."""
    reference, roles = _de0_cv()
    with pytest.raises(PllError, match="needs 4 PLL outputs"):
        solve(reference, roles, CYCLONE_V | {"outputs_max": 3})


def test_altpll_writes_the_measured_primitive() -> None:
    """O texto do altpll tem os parâmetros do projeto M.0.2."""
    reference, roles = _de0_cv()
    altpll = {"ip": "altpll", "vco_mhz": [600, 1300], "outputs_max": 5}
    rendered, _ = generate_pll("p", reference, roles, altpll, "Cyclone IV E")
    text = rendered.text
    for fragment in (
        '.intended_device_family("Cyclone IV E")',
        ".inclk0_input_frequency(20000)",
        ".clk0_multiply_by(2)",
        ".clk0_divide_by(1)",
        '.clk1_phase_shift("4000")',
        '.clk3_phase_shift("7500")',
        ".clk3_multiply_by(20)",
        ".clk3_divide_by(13)",
        '.port_clk3("PORT_USED")',
        '.port_clk4("PORT_UNUSED")',
        "assign outclk_3 = clk_bus[3];",
        ") altpll_component (",
    ):
        check_in(fragment, text)
    check_equal(rendered.qsf_lines, ())


def test_an_unknown_primitive_is_the_extension_point() -> None:
    """Primitiva sem renderizador falha. Uma registrada funciona."""
    reference, roles = _de0_cv()
    other = {"ip": "other_pll", "vco_mhz": [600, 1300], "outputs_max": 5}
    with pytest.raises(PllIpPendingError, match="register_renderer"):
        generate_pll("p", reference, roles, other, "X")
    calls: list[str] = []

    def fake(module: str, _solution: PllSolution, _family: str) -> RenderedPll:
        calls.append(module)
        return RenderedPll(module, ".v", "fake", ())

    register_renderer("other_pll", fake)
    try:
        rendered, _ = generate_pll("p", reference, roles, other, "X")
        check_equal(rendered.text, "fake")
        check_equal(calls, ["p"])
        check(renderer_for("other_pll") is fake)
    finally:
        del pll_core.RENDERERS["other_pll"]
