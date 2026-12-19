"""As portas de depuração e de trace que `debug_pins` pede.

Cada chave vira uma porta do topo com nome fixo, ligada depois à porta
de mesmo papel do `soc`. A direção é a da chave, não a do `pins.yaml`,
porque os cabeçalhos de expansão são `inout`.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from riscv_tools.board_schema import bracketed, parse_debug_pins

ROLE = "debug"
CLOCK_PORT = "DBG_TCK"


@dataclass(frozen=True)
class DebugPort:
    """O que uma chave de `debug_pins` vira no topo.

    Attributes
    ----------
    name : str
        A porta do topo.
    direction : str
        `in` ou `out`.
    soc : str
        A porta do `soc`.
    vector : bool
        Se a porta é um vetor.
    """

    name: str
    direction: str
    soc: str
    vector: bool = False


# A ordem é a das portas no topo. `trace.aux` não tem porta: são os
# gatilhos ou a UART do `MIPI20`, que o `soc` não dirige.
DEBUG_PORTS = {
    "jtag.tck": DebugPort(CLOCK_PORT, "in", "i_jtag_tck"),
    "jtag.tms": DebugPort("DBG_TMS", "in", "i_jtag_tms"),
    "jtag.tdi": DebugPort("DBG_TDI", "in", "i_jtag_tdi"),
    "jtag.trst_n": DebugPort("DBG_TRST_N", "in", "i_jtag_trst_n"),
    "jtag.tdo": DebugPort("DBG_TDO", "out", "o_jtag_tdo"),
    "trace.clk": DebugPort("TRC_CLK", "out", "o_trc_clk"),
    "trace.data": DebugPort("TRC_DATA", "out", "o_trc_data", True),
}


def spelled_in(known: Iterable[str], name: str) -> str:
    """Dá a grafia de um bit que o arquivo de pinos usa.

    Parameters
    ----------
    known : Iterable of str
        Os nomes do `pins.yaml`.
    name : str
        Nome pedido, como `X1` ou `X[1]`.

    Returns
    -------
    str
        O próprio nome, quando está na lista ou não tem outra grafia
        nela; senão, o nome da lista para o mesmo bit.
    """
    listed = list(known)
    if name in listed:
        return name
    by_bits = {bracketed(found): found for found in listed}
    return by_bits.get(bracketed(name), name)


def debug_signals(
    platform: dict[str, object],
) -> list[tuple[str, DebugPort, tuple[str, ...]]]:
    """Lista as portas que a plataforma pede, com os sinais de cada uma.

    Parameters
    ----------
    platform : dict of {str: object}
        O `platform.yaml`.

    Returns
    -------
    list of tuple of (str, DebugPort, tuple of str)
        A chave, a porta e os nomes dos sinais da placa, na ordem de
        `DEBUG_PORTS`.
    """
    signals = parse_debug_pins(platform)[0]
    return [
        (key, port, signals[key])
        for key, port in DEBUG_PORTS.items()
        if key in signals
    ]


__all__ = [
    "CLOCK_PORT",
    "DEBUG_PORTS",
    "ROLE",
    "DebugPort",
    "debug_signals",
]
