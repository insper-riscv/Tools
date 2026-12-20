"""Escolhe a placa e o cabo de uma plataforma, por precedência.

Da fonte mais forte para a mais fraca: `--cable`, `--board-id`,
`--board`, o `board:` da plataforma e `auto`. Uma fonte mais fraca só
preenche o que a mais forte deixou em aberto. A chave de uma placa é o
IDCODE da cadeia mais o caminho estável da porta USB. Nem o nome do cabo
(que muda) nem o número de série USB (que se repete entre cabos) é
usado como chave.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from riscv_tools.board.errors import BoardBusyError, BoardError
from riscv_tools.board.inventory import Inventory
from riscv_tools.board.lock import is_free, read_owner
from riscv_tools.board.scan import (
    CableReport,
    PortResolver,
    chain_matches,
    fpga_of,
    scan,
)
from riscv_tools.board_check import check_chain
from riscv_tools.board_schema import Board
from riscv_tools.jtag.hardware import Cable, ChainDevice, same_idcode

AUTO = "auto"


@dataclass(frozen=True)
class Request:
    """O que o chamador pediu.

    Attributes
    ----------
    cable : str or None
        `--cable`, o nome do cabo, forçado.
    board_id : str or None
        `--board-id`, uma entrada do inventário.
    board : str or None
        `--board`, um identificador de placa.
    platform_board : str or None
        O `board:` da plataforma, um identificador de placa ou `auto`.
    allowed : tuple of str
        A lista `boards` da plataforma, as placas que `auto` pode pegar.
    free : bool
        Pega a primeira placa livre entre iguais em vez de falhar por
        ambiguidade.
    """

    cable: str | None = None
    board_id: str | None = None
    board: str | None = None
    platform_board: str | None = None
    allowed: tuple[str, ...] = ()
    free: bool = False


@dataclass(frozen=True)
class Environment:
    """O host visto pela escolha.

    Attributes
    ----------
    boards : dict of {str: Board}
        As placas conhecidas.
    inventory : Inventory
        O inventário do host.
    cables : list of Cable
        Os cabos que o `jtagconfig` listou.
    resolve_port : callable
        Leva `<bus>-<port>` ao caminho estável da porta.
    lock_free : callable
        Diz se um arquivo de trava está livre.
    """

    boards: dict[str, Board]
    inventory: Inventory
    cables: list[Cable]
    resolve_port: PortResolver
    lock_free: Callable[[Path], bool] = is_free

    def reports(self) -> list[CableReport]:
        """Identifica os cabos do host.

        Returns
        -------
        list of CableReport
            A varredura do host.
        """
        return scan(
            self.cables, self.boards, self.inventory, self.resolve_port
        )


@dataclass(frozen=True)
class Wire:
    """Por onde se chega à FPGA de uma placa.

    Attributes
    ----------
    cable : str
        O nome do cabo para o `-c` do Quartus, válido nesta sessão.
    fpga : ChainDevice
        A FPGA na cadeia do cabo.
    port : str or None
        O caminho estável da porta USB.
    """

    cable: str
    fpga: ChainDevice
    port: str | None


@dataclass(frozen=True)
class Selection:
    """Uma placa escolhida, com o que um programa precisa para usá-la.

    Attributes
    ----------
    board : str
        O identificador da placa.
    id : str
        O nome desta placa física (id do inventário ou
        `<board>-<host>`).
    wire : Wire
        O cabo, a FPGA nele e a porta USB.
    lock_file : Path
        O arquivo de trava da placa.
    warnings : tuple of str
        O que o IDCODE não prova, para mostrar ao usuário.
    free : bool or None
        Se a trava estava livre na checagem, None quando não checada.
    """

    board: str
    id: str
    wire: Wire
    lock_file: Path
    warnings: tuple[str, ...] = field(default=())
    free: bool | None = None

    @property
    def cable(self) -> str:
        """Retorna o nome do cabo para o `-c` do Quartus."""
        return self.wire.cable

    @property
    def device(self) -> str:
        """Retorna a identidade do Quartus da FPGA no cabo.

        Returns
        -------
        str
            O texto `@1: 5CE(BA4|FA4) (0x02B050DD)`.
        """
        return self.wire.fpga.identity

    @property
    def idcode(self) -> str:
        """Retorna o IDCODE da FPGA."""
        return self.wire.fpga.idcode

    @property
    def port(self) -> str | None:
        """Retorna o caminho estável da porta USB."""
        return self.wire.port

    def as_dict(self) -> dict[str, Any]:
        """Retorna a escolha como dados simples para JSON.

        Returns
        -------
        dict of {str: Any}
            Os campos, com o arquivo de trava como texto.
        """
        return {
            "board": self.board,
            "id": self.id,
            "cable": self.cable,
            "device": self.device,
            "idcode": self.idcode,
            "port": self.port,
            "lock_file": str(self.lock_file),
            "warnings": list(self.warnings),
            "free": self.free,
        }


def _warnings(spec: Board, cable: Cable) -> tuple[str, ...]:
    """Diz o que o IDCODE não prova (caso 6 e caso 4)."""
    fpga = fpga_of(spec)
    for device in cable.devices:
        if same_idcode(device.idcode, fpga.idcode) and "/" in device.name:
            return (
                f"IDCODE {device.idcode} does not prove the variant: Quartus "
                f"names it {device.name} and {spec.board} declares "
                f"{spec.device}",
            )
    return ()


def _selection(env: Environment, report: CableReport, board: str) -> Selection:
    """Monta a escolha de um cabo tomado como uma placa."""
    spec = env.boards[board]
    fpga = fpga_of(spec)
    device = next(
        d for d in report.cable.devices if same_idcode(d.idcode, fpga.idcode)
    )
    entry = report.entry
    host = env.inventory.host
    lock = env.inventory.lock_path(board, entry)
    return Selection(
        board,
        entry.id if entry else f"{board}-{host}",
        Wire(report.cable.name, device, report.port),
        lock,
        _warnings(spec, report.cable),
        env.lock_free(lock),
    )


def _searched(env: Environment, wanted: set[str] | None) -> str:
    """Lista os IDCODEs buscados e os cabos vistos, para um erro."""
    names = sorted(wanted if wanted is not None else env.boards)
    ids = sorted(
        {fpga_of(env.boards[n]).idcode for n in names if n in env.boards}
    )
    seen = [c.name for c in env.cables] or ["no cable"]
    return f"searched IDCODEs {', '.join(ids)}; cables seen: {', '.join(seen)}"


def present(
    env: Environment, wanted: set[str] | None = None
) -> list[Selection]:
    """Lista as placas presentes no host.

    Parameters
    ----------
    env : Environment
        O host.
    wanted : set of str, optional
        Fica só com estas placas. Sem ele, todas as conhecidas.

    Returns
    -------
    list of Selection
        Uma por par (cabo utilizável, placa que ele pode ser), na ordem
        das portas.
    """
    return [
        _selection(env, report, board)
        for report in env.reports()
        if report.problem is None
        for board in report.boards
        if wanted is None or board in wanted
    ]


def _describe(options: list[Selection]) -> str:
    """Lista escolhas para um erro de ambiguidade."""
    return "; ".join(
        f"{s.id} on {s.cable} at {s.port or 'unknown port'}" for s in options
    )


def _no_board(env: Environment, wanted: set[str] | None) -> BoardError:
    """Monta o erro de um pedido a que nada responde."""
    problems = [r.problem for r in env.reports() if r.problem]
    detail = f" ({'; '.join(problems)})" if problems else ""
    case = 8 if any("case 8" in p for p in problems) else 7
    return BoardError(
        f"no board found: {_searched(env, wanted)}{detail}", case=case
    )


def _busy(options: list[Selection]) -> BoardBusyError:
    """Monta o erro de placas que estão todas em uso."""
    parts: list[str] = []
    for option in options:
        owner = read_owner(option.lock_file)
        who = f"{owner.user}@{owner.host}: {owner.command}" if owner else "?"
        parts.append(f"{option.id} ({option.lock_file}) held by {who}")
    return BoardBusyError("every matching board is busy: " + "; ".join(parts))


def _pick(
    env: Environment,
    options: list[Selection],
    request: Request,
    wanted: set[str] | None,
) -> Selection:
    """Pega a única placa das opções ou diz por que não há."""
    if not options:
        raise _no_board(env, wanted)
    if len(options) == 1:
        return options[0]
    free = [o for o in options if o.free]
    if request.free:
        if not free:
            raise _busy(options)
        return free[0]
    raise BoardError(
        f"{len(options)} boards match, pick one with --board-id or "
        f"--cable, or take the first free with --free: {_describe(options)}",
        case=2,
    )


def _forced_report(env: Environment, request: Request) -> CableReport:
    """Acha o relatório do cabo que foi forçado."""
    for report in env.reports():
        if report.cable.name == request.cable:
            if report.cable.broken:
                raise BoardError(report.problem or "chain broken", case=8)
            return report
    names = ", ".join(c.name for c in env.cables) or "none"
    raise BoardError(
        f"cable {request.cable!r} not found; cables: {names}", case=7
    )


def _chain_mismatch(
    env: Environment, request: Request, expected: str | None, cable: Cable
) -> BoardError:
    """Monta o erro de um cabo forçado com a cadeia errada."""
    observed = [d.idcode for d in cable.devices]
    found = (
        check_chain(env.boards[expected], request.cable or "", observed)
        if expected
        else []
    )
    text = (
        found[0].text
        if found
        else f"the chain of {request.cable} matches no known board: {observed}"
    )
    return BoardError(text, case=7)


def _by_cable(env: Environment, request: Request) -> Selection:
    """Usa o cabo forçado, ainda conferindo o IDCODE."""
    report = _forced_report(env, request)
    expected = _expected_board(request)
    if expected is not None and expected not in env.boards:
        raise BoardError(f"unknown board {expected!r}")
    options = [expected] if expected else list(report.candidates)
    options = [
        b for b in options if chain_matches(env.boards[b], report.cable)
    ]
    if not options:
        raise _chain_mismatch(env, request, expected, report.cable)
    if len(options) > 1:
        raise BoardError(
            f"{request.cable} may be {', '.join(options)}; add --board",
            case=5,
        )
    return _selection(env, report, options[0])


def _expected_board(request: Request) -> str | None:
    """Nomeia a placa que uma fonte mais fraca pede, se houver.

    Um cabo forçado dispensa o inventário, então `--board-id` não nomeia
    uma placa aqui.
    """
    for name in (request.board, request.platform_board):
        if name and name != AUTO:
            return name
    return None


def _by_id(env: Environment, request: Request) -> Selection:
    """Usa uma entrada do inventário."""
    entry = env.inventory.by_id(request.board_id or "")
    if entry is None:
        known = ", ".join(e.id for e in env.inventory.entries) or "none"
        raise BoardError(
            f"board id {request.board_id!r} is not in the inventory; "
            f"known ids: {known}"
        )
    if entry.usb_path is None:
        raise BoardError(
            f"{entry.id}: the inventory entry has no usb_path to find its "
            "cable"
        )
    for report in env.reports():
        if report.port == entry.usb_path:
            if report.problem is not None:
                raise BoardError(report.problem)
            return _selection(env, report, entry.board)
    raise BoardError(
        f"{entry.id}: no cable at {entry.usb_path}; is the board plugged "
        "into its port and powered?"
    )


def _by_name(env: Environment, request: Request, name: str) -> Selection:
    """Usa a placa nomeada, conferindo o IDCODE."""
    if name not in env.boards:
        known = ", ".join(env.boards) or "none"
        raise BoardError(f"unknown board {name!r}; known boards: {known}")
    return _pick(env, present(env, {name}), request, {name})


def _by_auto(env: Environment, request: Request) -> Selection:
    """Resolve pelo JTAG entre as placas presentes e livres."""
    wanted = set(request.allowed) if request.allowed else None
    options = present(env, wanted)
    free = [o for o in options if o.free]
    if options and not free:
        raise _busy(options)
    return _pick(env, free, request, wanted)


def select_board(env: Environment, request: Request) -> Selection:
    """Escolhe a placa e o cabo de um pedido.

    Parameters
    ----------
    env : Environment
        O host.
    request : Request
        As fontes da escolha.

    Returns
    -------
    Selection
        A placa escolhida.

    Raises
    ------
    BoardError
        Nada corresponde, ou mais de uma corresponde (o erro traz o
        número do caso do plano), ou a cadeia está quebrada.
    BoardBusyError
        Todas as placas correspondentes estão em uso.
    """
    if request.cable:
        return _by_cable(env, request)
    if request.board_id:
        return _by_id(env, request)
    name = request.board or request.platform_board
    if name and name != AUTO:
        return _by_name(env, request, name)
    return _by_auto(env, request)
