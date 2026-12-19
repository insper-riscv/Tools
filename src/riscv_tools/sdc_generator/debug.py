"""Escreve as restrições dos pinos de depuração e de trace.

O `TCK` dos pinos é um relógio próprio, sem relação com os do PLL: o
Debug Module o cruza com o núcleo por um handshake, então os dois
domínios só têm o limite de atraso dos sincronizadores. Os pinos de
trace não têm requisito de saída, porque a sonda ajusta o atraso com o
padrão de calibração do `PIB`.
"""

from riscv_tools.board_ports import Port
from riscv_tools.board_ports.debug import CLOCK_PORT, ROLE

# 10 MHz, a frequência mais alta que os adaptadores são configurados
# para usar neste projeto.
TCK_PERIOD_NS = 100
# Atraso de entrada e de saída dos pinos JTAG, do adaptador e da fiação.
PIN_DELAY_NS = 10
_CLOCK = "dbg_tck"


def _named(ports: tuple[Port, ...], *keys: str) -> list[str]:
    """Lista os alvos `get_ports` das chaves presentes."""
    return [
        f"{port.name}[*]" if port.vector else port.name
        for port in ports
        if port.role == ROLE and port.pin in keys
    ]


def debug_clock(ports: tuple[Port, ...]) -> list[str]:
    """Declara o relógio do pino `TCK`.

    Parameters
    ----------
    ports : tuple of Port
        As portas do topo.

    Returns
    -------
    list of str
        O `create_clock`; vazio sem o JTAG nos pinos.
    """
    if not _named(ports, "jtag.tck"):
        return []
    return [
        f"create_clock -name {_CLOCK} -period {TCK_PERIOD_NS:.3f} "
        f"[get_ports {CLOCK_PORT}]"
    ]


def _jtag_lines(ports: tuple[Port, ...], bound: str) -> list[str]:
    """Escreve os atrasos dos pinos JTAG e o cruzamento com o núcleo."""
    if not _named(ports, "jtag.tck"):
        return []
    lines = [
        "",
        "# O TCK dos pinos encontra o núcleo só no handshake do Debug Module.",
        f"set_max_delay -from $core_clocks -to [get_clocks {_CLOCK}] {bound}",
        f"set_max_delay -from [get_clocks {_CLOCK}] -to $core_clocks {bound}",
        f"set_min_delay -from $core_clocks -to [get_clocks {_CLOCK}] -{bound}",
        f"set_min_delay -from [get_clocks {_CLOCK}] -to $core_clocks -{bound}",
    ]
    for pin in _named(ports, "jtag.tms", "jtag.tdi"):
        lines += [
            f"set_input_delay -clock {_CLOCK} -max {PIN_DELAY_NS} "
            f"[get_ports {{{pin}}}]",
            f"set_input_delay -clock {_CLOCK} -min 0 [get_ports {{{pin}}}]",
        ]
    for pin in _named(ports, "jtag.tdo"):
        lines += [
            f"set_output_delay -clock {_CLOCK} -max {PIN_DELAY_NS} "
            f"[get_ports {{{pin}}}]",
            f"set_output_delay -clock {_CLOCK} -min 0 [get_ports {{{pin}}}]",
        ]
    lines += [
        f"set_false_path -from [get_ports {{{pin}}}]"
        for pin in _named(ports, "jtag.trst_n")
    ]
    return lines


def debug_section(ports: tuple[Port, ...], bound: str) -> list[str]:
    """Escreve as restrições dos pinos de depuração e de trace.

    Parameters
    ----------
    ports : tuple of Port
        As portas do topo.
    bound : str
        O menor período do SoC, o limite dos cruzamentos.

    Returns
    -------
    list of str
        As linhas; vazias sem `debug_pins`.
    """
    lines = _jtag_lines(ports, bound)
    trace = _named(ports, "trace.clk", "trace.data")
    if trace:
        lines += [
            "",
            "# Os pinos de trace são amostrados por uma sonda que ajusta o",
            "# atraso com o padrão de calibração.",
        ]
        lines += [f"set_false_path -to [get_ports {{{pin}}}]" for pin in trace]
    return lines
