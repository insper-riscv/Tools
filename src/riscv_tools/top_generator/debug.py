"""Liga a depuração e o trace do topo ao `soc`.

Os pinos vêm de `debug_pins`. Com `DBG_JTAG` `VIRTUAL` o topo
instancia o `virtual_jtag`, como faz com a UART e o display, e leva a
cadeia às portas `i_debug_*`.
"""

from typing import Any, cast

from riscv_tools.board_ports.debug import DEBUG_PORTS, ROLE
from riscv_tools.memory_map.core_profile import CORE_PARAMETERS
from riscv_tools.top_generator.spec import TopSpec, role_ports

# Índice do nó Virtual JTAG da depuração; o 0 é o carregador da memória
# de instruções, o 1 a UART, o 2 o display, o 3 a depuração da SDRAM e
# o 4 a da SRAM (`host_map.SRAM_INSTANCE`).
DEBUG_JTAG_INSTANCE = 5
# Porta do `soc` e sinal do topo de cada ponta da cadeia.
_CHAIN = (
    ("i_debug_tck", "debug_tck"),
    ("i_debug_tdi", "debug_tdi"),
    ("o_debug_tdo", "debug_tdo"),
    ("i_debug_ir_in", "debug_ir_in"),
    ("i_debug_state_cdr", "debug_cdr"),
    ("i_debug_state_sdr", "debug_sdr"),
    ("i_debug_state_udr", "debug_udr"),
)


def _virtual(spec: TopSpec) -> bool:
    """Diz se a plataforma pede o transporte virtual."""
    loaded = cast(dict[str, Any], spec.platform.get(CORE_PARAMETERS) or {})
    core = cast(dict[str, Any], spec.platform.get("core") or {})
    written = cast(dict[str, Any], core.get("parameters") or {})
    return (written | loaded).get("DBG_JTAG") == "VIRTUAL"


def debug_ports(spec: TopSpec) -> list[str]:
    """Liga as portas de depuração e de trace do SoC.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de porta; vazia sem `debug_pins` nem Virtual
        JTAG.
    """
    pins = [
        f"{DEBUG_PORTS[port.pin].soc} => {port.name}"
        for port in role_ports(spec, ROLE)
    ]
    if _virtual(spec):
        pins += [f"{port} => {signal}" for port, signal in _CHAIN]
    return pins


def debug_signals(spec: TopSpec) -> list[str]:
    """Declara os sinais da cadeia Virtual JTAG.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As declarações; vazia sem Virtual JTAG.
    """
    if not _virtual(spec):
        return []
    return [
        "\tsignal debug_tck, debug_tdi, debug_tdo : std_logic;",
        "\tsignal debug_ir_in : std_logic_vector(4 downto 0);",
        "\tsignal debug_cdr, debug_sdr, debug_udr : std_logic;",
    ]


def debug_wiring(spec: TopSpec) -> list[str]:
    """Instancia o nó Virtual JTAG da depuração.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As linhas; vazia sem Virtual JTAG.
    """
    if not _virtual(spec):
        return []
    return [
        "\t-- Depuração pela JTAG: nó Virtual JTAG do DTM.",
        "\tdebug_vjtag : entity work.virtual_jtag",
        f"\t\tgeneric map (instance_index => {DEBUG_JTAG_INSTANCE}, "
        'auto_instance_index => "NO", ir_width => 5)',
        "\t\tport map (o_tck => debug_tck, o_tdi => debug_tdi, "
        "i_tdo => debug_tdo, o_ir_in => debug_ir_in,",
        "\t\t\to_state_cdr => debug_cdr, o_state_sdr => debug_sdr, "
        "o_state_udr => debug_udr, o_state_uir => open);",
        "",
    ]
