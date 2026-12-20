"""Valores gravados nos arquivos do Quartus não viram comandos."""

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
    """Nenhum valor do projeto pode ser lido como Tcl."""
    with pytest.raises(ValueError, match="E "):
        render_qsf(change)


def test_the_qpf_refuses_tcl_syntax() -> None:
    """O nome da revisão também é Tcl."""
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
    """Pino e padrão de E/S do catálogo não são confiáveis."""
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
    """A lista `qsf` de uma família não roda nada."""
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
    """As linhas que o catálogo real escreve continuam aceitas."""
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
    """Só passam as atribuições listadas, seja qual for o valor."""
    with pytest.raises(ValueError, match="E qsf line"):
        assignment_line(f"set_global_assignment -name {name} a.tcl")
