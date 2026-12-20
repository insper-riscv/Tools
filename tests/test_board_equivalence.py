"""Testes de board_equivalence (a DE0-CV gerada contra a real)."""

from multifpga_support import FIXTURES, generated
from support import check, check_equal, check_in

from riscv_tools.board_equivalence import HandWritten, compare
from riscv_tools.board_equivalence.core import Report, pins_of

HAND = FIXTURES / "handwritten"
NAME = "de0_cv_de0_cv"


def _hand() -> HandWritten:
    """Lê os arquivos escritos à mão, como no Insper-RISC-V."""
    return HandWritten(
        (HAND / "de0-cv.qsf").read_text(),
        (HAND / "de0-cv.sdc").read_text(),
        (HAND / "sdram_platform_pll.v").read_text(),
    )


def _generated() -> HandWritten:
    """Lê os arquivos que o gerador escreve para a DE0-CV."""
    files = generated("de0-cv").files
    return HandWritten(
        files[f"{NAME}.qsf"], files[f"{NAME}.sdc"], files[f"{NAME}_pll.v"]
    )


def _report() -> Report:
    """Compara com o módulo da PLL renomeado."""
    return compare(
        _hand(), _generated(), {"sdram_platform_pll": f"{NAME}_pll"}
    )


def test_pins_assignments_project_constraints_and_pll_are_equivalent() -> None:
    """Pinos, assignments, constraints e a PLL batem."""
    report = _report()
    for name in ("pins", "assignments", "project", "constraints", "pll"):
        section = report.section(name)
        check(section.equivalent, f"{name}: {section}")
        check_equal(section.only_handwritten, [])
        check_equal(section.changed, [])


def test_the_pin_count_is_the_one_of_the_handwritten_qsf() -> None:
    """107 pinos ativos, como a conferência do pacote da placa achou."""
    check_equal(len(pins_of(_hand().qsf)), 107)
    check_equal(pins_of(_hand().qsf), pins_of(_generated().qsf))


def test_the_only_extras_are_the_false_paths_of_the_new_ports() -> None:
    """O SDC gerado também libera as chaves e os botões."""
    extra = _report().section("constraints").only_generated
    check_equal(len(extra), 2)
    check_in("set_false_path -from [get_ports {SW[*]}]", extra)


def test_the_sources_differ_only_by_the_files_replaced() -> None:
    """Sem um fechamento, o relatório lista os fontes do topo antigo."""
    report = _report().section("sources")
    check_in("de0-cv_top.vhd", " ".join(report.only_handwritten))
    check_in("de0_cv_de0_cv_top.vhd", " ".join(report.only_generated))


def test_a_changed_pin_is_reported() -> None:
    """Mover um pino aparece como mudança nesse sinal."""
    gen = _generated()
    moved = gen.qsf.replace(
        "set_location_assignment PIN_M9 -to CLOCK_50",
        "set_location_assignment PIN_M10 -to CLOCK_50",
    )
    report = compare(
        _hand(),
        HandWritten(moved, gen.sdc, gen.pll),
        {"sdram_platform_pll": f"{NAME}_pll"},
    )
    check_equal(
        report.section("pins").changed,
        ["CLOCK_50: M9 / 3.3-V LVTTL -> M10 / 3.3-V LVTTL"],
    )
    check(not report.equivalent)


def test_a_changed_phase_or_constraint_is_reported() -> None:
    """Uma fase da PLL e um atraso do SDC aparecem."""
    gen = _generated()
    report = compare(
        _hand(),
        HandWritten(
            gen.qsf,
            gen.sdc.replace("-max 1.5", "-max 1.6"),
            gen.pll.replace('"4000 ps"', '"3875 ps"'),
        ),
        {"sdram_platform_pll": f"{NAME}_pll"},
    )
    check(report.section("pll").changed)
    check(report.section("constraints").only_handwritten)
    check_in("[pll] DIFFERENT", report.render())
