"""As regras sobre o que a placa é, V16, V17 e V18."""

from riscv_tools.board_check.context import BOARD_KEY, Context
from riscv_tools.board_check.findings import Finding, error, warning
from riscv_tools.board_check.rules_buses import used_signals as bus_signals
from riscv_tools.board_ports.blocks import missing_block_roles
from riscv_tools.board_schema import (
    Board,
    bracketed,
    expand_group,
    parse_debug_pins,
    role_signals,
)
from riscv_tools.memory_map.board_gpio import board_gpio_list


def used_signals(ctx: Context) -> list[str]:
    """Lista os sinais da placa que a plataforma usa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of str
        O relógio de referência, o reset, os grupos dos papéis que a
        plataforma pede, no `io` ou num bloco, e o console, como nomes
        do arquivo de pinos. Os sinais das memórias são os prefixos,
        listados à parte.
    """
    board = ctx.board
    names: list[str] = [
        c.signal
        for c in board.clocks.inputs
        if c.name == board.clocks.reference
    ]
    names += expand_group(board.clocks.reset_signal)
    roles = list(ctx.fields.io)
    roles += missing_block_roles(ctx.platform, set(roles))
    for role in roles:
        if role in board.io:
            names += role_signals(board.io[role])
    # Um periférico `gpio` sem `io.gpio` toma a expansão da placa.
    if (
        "gpio" not in roles
        and "gpio" in board.io
        and board_gpio_list(ctx.platform)
    ):
        names += role_signals(board.io["gpio"])
    if ctx.fields.console == "pins":
        names += list(board.console.uart)
    for signals in parse_debug_pins(ctx.platform)[0].values():
        names += signals
    return names + bus_signals(ctx)[0]


def _used_prefixes(ctx: Context) -> list[str]:
    """Lista os prefixos dos sinais dos dispositivos em uso.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of str
        Os prefixos das memórias realizadas com um dispositivo.
    """
    found: list[str] = []
    for use in ctx.used_devices().values():
        memory = ctx.board.memories.get(BOARD_KEY[str(use.device)])
        if memory is not None:
            found += [f"{prefix}_" for prefix in memory.signals]
    return found + bus_signals(ctx)[1]


def rule_v16(ctx: Context) -> list[Finding]:
    """Relata um pino apenas inferido e não aceito.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Um erro por pino inferido em uso.
    """
    if ctx.pins is None or ctx.accept_inferred_pins:
        return []
    # As duas grafias de um bit (`X1` e `X[1]`) são o mesmo sinal.
    names = {bracketed(name) for name in used_signals(ctx)}
    prefixes = tuple(_used_prefixes(ctx))
    return [
        error(
            "V16",
            f"pin {pin.pin} for {pin.name} is inferred, not confirmed; "
            "pass --accept-inferred-pins",
        )
        for pin in ctx.pins
        if pin.confirmed == "inferred"
        and (bracketed(pin.name) in names or pin.name.startswith(prefixes))
    ]


def rule_v18(ctx: Context) -> list[Finding]:
    """Avisa de família sem calibração ou capacidade desconhecida.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Os avisos.
    """
    found: list[Finding] = []
    if not ctx.calibrated:
        found.append(
            warning(
                "V18",
                f"family '{ctx.family.family}' has no calibration; "
                "capacity estimate skipped, only the fit decides",
            )
        )
    board = ctx.board
    capacities = {
        "logic": board.resources.logic.total,
        "block_ram": board.resources.block_ram.total,
        "multipliers": board.resources.multipliers.total,
        "plls": board.resources.plls,
    }
    found.extend(
        warning(
            "V18",
            f"board '{board.board}' has no capacity for {name}; "
            "its estimate is skipped, only the fit decides",
        )
        for name, total in capacities.items()
        if total is None
    )
    return found


def check_chain(
    board: Board, cable: str, observed: list[str]
) -> list[Finding]:
    """Compara a cadeia JTAG lida de um cabo com a da placa.

    Parameters
    ----------
    board : Board
        A placa em que a plataforma roda.
    cable : str
        Como o cabo é nomeado na mensagem (`[1-3]`).
    observed : list of str
        Os IDCODEs da cadeia, em ordem, em hexadecimal.

    Returns
    -------
    list of Finding
        O erro (V17) quando a cadeia não é a que a placa espera.
    """
    expected = [device.idcode for device in board.jtag.chain]
    actual = [code.upper() for code in observed]
    if expected == actual:
        return []
    return [
        error(
            "V17",
            f"board '{board.board}' expects IDCODE {', '.join(expected)} "
            f"on cable {cable} but the chain has {', '.join(actual)}",
        )
    ]
