"""Escreve as restrições mínimas de temporização de um projeto ASIC."""

from riscv_tools.board_clocks import ClockRole
from riscv_tools.new_project.asic_design import AsicDesign
from riscv_tools.top_generator.asic import clock_plan


def _clock(role: ClockRole) -> str:
    """Escreve o `create_clock` de uma entrada de clock."""
    period = float(role.period_ns)
    rise = (role.phase_ps / 1000) % period
    fall = (rise + period / 2) % period
    edges = f"{rise:.3f} {fall:.3f}"
    if fall < rise:
        edges = f"{rise:.3f} {fall + period:.3f}"
    return (
        f"create_clock -name clk_{role.role} -period {period:.3f} "
        f"-waveform {{{edges}}} [get_ports i_clk_{role.role}]"
    )


def sdc_text(design: AsicDesign) -> str:
    """Escreve as restrições dos dois clocks e do reset assíncrono.

    Parameters
    ----------
    design : AsicDesign
        O projeto.

    Returns
    -------
    str
        O `.sdc`. Os atrasos de entrada e de saída dependem da placa em
        volta do chip e não são escritos.
    """
    plan = clock_plan(design.top.platform)
    lines = [
        f"# Constraints of {design.top.entity}; generated, do not edit.",
        "# Input and output delays depend on what surrounds the chip.",
        *(_clock(role) for role in plan.roles),
        "set_false_path -from [get_ports i_rst]",
        "",
    ]
    return "\n".join(lines)
