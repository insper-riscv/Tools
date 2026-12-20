"""Confere o catálogo de placas, famílias e chips por si só.

Independe de qualquer plataforma. Todo arquivo segue o seu esquema, toda
placa nomeia uma família e chips que existem e todo sinal que uma placa
cita é um sinal do arquivo de pinos dela. Um pino dividido por dois
sinais precisa estar em `conflicts` no arquivo de pinos.
"""

from collections import defaultdict

from riscv_tools.board_schema import (
    Board,
    Catalog,
    NotFoundError,
    Pin,
    SchemaError,
    VideoMode,
    bracketed,
    bus_signals,
    expand_group,
    role_signals,
)


def _bus_cited(board: Board) -> list[tuple[str, str]]:
    """Lista os sinais que os `buses` de uma placa citam.

    Parameters
    ----------
    board : Board
        A placa.

    Returns
    -------
    list of tuple of (str, str)
        O sinal e a cópia do papel que o nomeia.
    """
    return [
        (signal, f"buses.{role}[{index}]")
        for role, copies in board.buses.items()
        for index, copy in enumerate(copies)
        for signal in bus_signals(copy)
    ]


def _cited(board: Board) -> list[tuple[str, str]]:
    """Lista os sinais que uma placa cita e onde os cita.

    Parameters
    ----------
    board : Board
        A placa.

    Returns
    -------
    list of tuple of (str, str)
        O sinal e o campo que o nomeia. Os prefixos das memórias vêm com
        um sublinhado no fim.
    """
    cited = [
        (c.signal, f"clocks.inputs {c.name}") for c in board.clocks.inputs
    ]
    cited.append((board.clocks.reset_signal, "clocks.reset"))
    for role, entry in board.io.items():
        cited += [(s, f"io.{role}") for s in role_signals(entry)]
    cited += _bus_cited(board)
    cited += [
        (signal, f"connectors.{name}")
        for name, headers in board.connectors.items()
        for group in headers
        for signal in expand_group(group)
    ]
    if board.video is not None:
        cited.append((f"{board.video.signals}_", "io.video"))
    cited += [(signal, "console.uart") for signal in board.console.uart]
    for kind, memory in board.memories.items():
        cited += [(f"{p}_", f"memories.{kind}") for p in memory.signals]
    return cited


def _pin_problems(
    board: Board, pins: list[Pin], allowed: set[str]
) -> list[str]:
    """Confere os sinais de uma placa com o arquivo de pinos dela.

    Parameters
    ----------
    board : Board
        A placa.
    pins : list of Pin
        Os sinais dela.
    allowed : set of str
        Os pinos que o arquivo de pinos lista em `conflicts`.

    Returns
    -------
    list of str
        Um problema por sinal citado que não existe e por pino usado duas
        vezes fora de `conflicts`.
    """
    names = {pin.name for pin in pins}
    names |= {bracketed(pin.name) for pin in pins}
    problems = [
        f"board {board.board}: {where} cites {name}, which is not in pins"
        for name, where in _cited(board)
        if not (
            any(n.startswith(name) for n in names)
            if name.endswith("_")
            else name in names
        )
    ]
    by_pin: dict[str, list[str]] = defaultdict(list)
    for pin in pins:
        by_pin[pin.pin].append(pin.name)
    problems += [
        f"board {board.board}: pin {number} is used by "
        f"{', '.join(users)} and is not in conflicts"
        for number, users in by_pin.items()
        if len(users) > 1 and number not in allowed
    ]
    return problems


def _mode_problems(board: Board, modes: dict[str, VideoMode]) -> list[str]:
    """Confere se os modos que a placa lista estão no catálogo.

    Parameters
    ----------
    board : Board
        A placa.
    modes : dict of str to VideoMode
        O catálogo de modos de vídeo.

    Returns
    -------
    list of str
        Um problema por modo listado que falta no catálogo.
    """
    if board.video is None:
        return []
    return [
        f"board {board.board}: io.video.modes cites {mode}, which is not "
        f"in video-modes.yaml"
        for mode in board.video.modes
        if mode not in modes
    ]


def _check_board(
    catalog: Catalog, name: str, modes: dict[str, VideoMode]
) -> list[str]:
    """Confere uma placa e tudo o que ela nomeia.

    Parameters
    ----------
    catalog : Catalog
        O catálogo.
    name : str
        A placa.
    modes : dict of str to VideoMode
        O catálogo de modos de vídeo.

    Returns
    -------
    list of str
        Os problemas.
    """
    try:
        board = catalog.load_board(name)
        problems: list[str] = []
        if board.family not in catalog.family_names():
            problems.append(f"board {name}: family {board.family} not found")
        problems += [
            f"board {name}: chip {m.chip} not found"
            for m in board.memories.values()
            if m.chip and m.chip not in catalog.chip_names()
        ]
        pins = catalog.load_pins(name, board)
        conflicts = catalog.load_conflicts(name, board)
    except (SchemaError, NotFoundError) as bad:
        if isinstance(bad, SchemaError):
            return list(bad.problems)
        return [str(bad)]
    return (
        problems
        + _mode_problems(board, modes)
        + _pin_problems(board, pins, conflicts)
    )


def check_catalog(catalog: Catalog) -> list[str]:
    """Confere toda família, chip e placa do catálogo.

    Parameters
    ----------
    catalog : Catalog
        O catálogo.

    Returns
    -------
    list of str
        Os problemas, vazio quando o catálogo é coerente.
    """
    problems: list[str] = []
    for family in catalog.family_names():
        try:
            catalog.load_family(family)
        except SchemaError as bad:
            problems += bad.problems
    for chip in catalog.chip_names():
        try:
            catalog.load_chip(chip)
        except SchemaError as bad:
            problems += bad.problems
    modes: dict[str, VideoMode] = {}
    try:
        modes = catalog.load_video_modes()
    except SchemaError as bad:
        problems += bad.problems
    for board in catalog.board_names():
        problems += _check_board(catalog, board, modes)
    return problems
