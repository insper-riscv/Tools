"""Write the minimum timing constraints of an ASIC design."""

from riscv_tools.board_clocks import ClockRole
from riscv_tools.new_project.asic_design import AsicDesign
from riscv_tools.top_generator.asic import clock_plan


def _clock(role: ClockRole) -> str:
    """Write the `create_clock` of one clock input."""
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
    """Write the constraints: the two clocks and the async reset.

    Parameters
    ----------
    design : AsicDesign
        The design.

    Returns
    -------
    str
        The `.sdc`. Input and output delays depend on the board around
        the chip and are not written.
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
