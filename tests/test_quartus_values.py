"""Values written to the Quartus files must not become commands."""

from dataclasses import replace

import pytest
from multifpga_support import inputs_of
from support import check_equal

from riscv_tools.board_ports import Port, build_ports
from riscv_tools.pin_assignments import render_pins
from riscv_tools.quartus_project import ProjectSpec, render_qpf, render_qsf
from riscv_tools.quartus_values import assignment_line

SPEC = ProjectSpec("p", "top", "Cyclone V", "5CEBA4F23C7", "p.sdc", ())


@pytest.mark.parametrize(
    "change",
    [
        replace(SPEC, family="Cyclone [exec id]"),
        replace(SPEC, family='V"; exec id; "'),
        replace(SPEC, device="X\nexec id"),
        replace(SPEC, top="$env(HOME)"),
        replace(SPEC, sdc="a.sdc;exec"),
        replace(SPEC, sources=("[exec id].vhd",)),
        replace(SPEC, sources=("a b.vhd",)),
    ],
)
def test_the_qsf_refuses_tcl_syntax(change: ProjectSpec) -> None:
    """No value of the project may be read as Tcl."""
    with pytest.raises(ValueError, match="E "):
        render_qsf(change)


def test_the_qpf_refuses_tcl_syntax() -> None:
    """The revision name is Tcl too."""
    with pytest.raises(ValueError, match="E "):
        render_qpf("p[exec id]")


@pytest.mark.parametrize(
    "change",
    [
        {"pin": "A1;exec"},
        {"io_standard": "3.3-V [exec id]"},
    ],
)
def test_the_pins_refuse_tcl_syntax(change: dict[str, str]) -> None:
    """Pin and I/O standard of the board catalog are not trusted."""
    port: Port = build_ports(inputs_of("de0-cv")).ports[0]
    bad = replace(port.signals[0], **change)
    signals = (bad, *port.signals[1:])
    with pytest.raises(ValueError, match="E "):
        render_pins((replace(port, signals=signals),), True)


@pytest.mark.parametrize(
    "line",
    [
        "set_global_assignment -name A [exec id]",
        "set_global_assignment -name A B\nexec id",
        'set_global_assignment -name A "B"; exec id',
        "set_global_assignment -name PRE_FLOW_SCRIPT_FILE a.tcl",
        "exec id",
    ],
)
def test_a_family_line_is_one_literal_assignment(line: str) -> None:
    """The `qsf` list of a family cannot run anything."""
    with pytest.raises(ValueError, match="E qsf line"):
        assignment_line(line)


@pytest.mark.parametrize(
    "line",
    [
        "set_global_assignment -name INTERNAL_FLASH_UPDATE_MODE "
        '"SINGLE IMAGE WITH ERAM"',
        "set_global_assignment -name INTERNAL_FLASH_UPDATE_MODE "
        "SINGLE_IMAGE_WITH_ERAM",
    ],
)
def test_the_family_lines_of_the_catalog_pass(line: str) -> None:
    """The lines the real catalog writes stay accepted."""
    check_equal(assignment_line(line), line)


@pytest.mark.parametrize(
    "name",
    [
        "QIP_FILE",
        "SIP_FILE",
        "SDC_FILE",
        "QSYS_FILE",
        "SOURCE_TCL_SCRIPT_FILE",
        "POST_MODULE_COMMAND",
        "UNKNOWN_ASSIGNMENT",
    ],
)
def test_a_family_line_cannot_bring_a_file(name: str) -> None:
    """Only the listed assignments pass, whatever their value."""
    with pytest.raises(ValueError, match="E qsf line"):
        assignment_line(f"set_global_assignment -name {name} a.tcl")
