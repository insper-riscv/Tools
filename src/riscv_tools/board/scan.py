"""Casa cada cabo do host com as placas que ele pode ser.

É o algoritmo do plano de identificação, passos 1 a 5. Os cabos vêm do
`jtagconfig`, cada um recebe o caminho estável da porta USB, cada cadeia
é comparada com o `jtag.chain` das placas conhecidas e o inventário do
host liga uma porta a uma placa. A ordem da listagem nunca decide entre
candidatas.
"""

from collections.abc import Callable
from dataclasses import dataclass

from riscv_tools.board.inventory import Inventory, InventoryEntry
from riscv_tools.board_check import check_chain
from riscv_tools.board_schema import Board
from riscv_tools.board_schema.model import JtagDevice
from riscv_tools.jtag.hardware import Cable

PortResolver = Callable[[str], str | None]


@dataclass(frozen=True)
class CableReport:
    """O que o host sabe sobre um cabo.

    Attributes
    ----------
    cable : Cable
        O cabo e a cadeia dele.
    port : str or None
        O caminho estável da porta USB, None quando o nome não tem.
    candidates : tuple of str
        As placas conhecidas cuja cadeia este cabo apresenta.
    entry : InventoryEntry or None
        A entrada do inventário da porta.
    problem : str or None
        Por que o cabo não pode ser usado, com o número do caso do
        plano.
    """

    cable: Cable
    port: str | None
    candidates: tuple[str, ...]
    entry: InventoryEntry | None = None
    problem: str | None = None

    @property
    def boards(self) -> tuple[str, ...]:
        """Retorna as placas que este cabo pode ser.

        Returns
        -------
        tuple of str
            A placa da entrada do inventário quando a porta tem uma,
            senão as candidatas.
        """
        return (self.entry.board,) if self.entry else self.candidates


def cable_kind(cable: Cable) -> str:
    """Diz o tipo de cabo pelo nome que o `jtagconfig` dá.

    Parameters
    ----------
    cable : Cable
        O cabo.

    Returns
    -------
    str
        `usb-blaster-ii` para os nomes `DE-SoC [USB-1]` e
        `USB-BlasterII`, `usb-blaster` para os demais.
    """
    name = cable.name.lower()
    if name.startswith(("de-soc", "usb-blasterii", "usb-blaster ii")):
        return "usb-blaster-ii"
    return "usb-blaster"


def fpga_of(board: Board) -> JtagDevice:
    """Dá o dispositivo FPGA da cadeia de uma placa.

    Parameters
    ----------
    board : Board
        A placa.

    Returns
    -------
    JtagDevice
        O elemento marcado `fpga`, ou o último.
    """
    marked = [d for d in board.jtag.chain if d.fpga]
    return marked[0] if marked else board.jtag.chain[-1]


def chain_matches(board: Board, cable: Cable) -> bool:
    """Diz se um cabo apresenta a cadeia que uma placa declara.

    O tipo de cabo precisa concordar, e a cadeia é comparada pela regra
    V17 do validador (`board_check.check_chain`), de modo que a
    comparação é escrita uma só vez.

    Parameters
    ----------
    board : Board
        A placa.
    cable : Cable
        O cabo.

    Returns
    -------
    bool
        Verdadeiro quando o cabo pode ser essa placa.
    """
    kind = board.jtag.cable
    if kind == "usb-blaster-ii" and cable_kind(cable) != kind:
        return False
    plain = kind in {"usb-blaster", "samd21-usbblaster"}
    if plain and cable_kind(cable) != "usb-blaster":
        return False
    observed = [d.idcode for d in cable.devices]
    return not check_chain(board, cable.name, observed)


def _problem(
    cable: Cable,
    candidates: tuple[str, ...],
    entry: InventoryEntry | None,
) -> str | None:
    """Diz por que um cabo não serve, ou None."""
    if cable.broken:
        return (
            f"case 8: the chain of {cable.name} is broken "
            f"({cable.error}); only powering the board off and on fixes it"
        )
    if entry is not None and entry.board not in candidates:
        seen = ", ".join(d.idcode for d in cable.devices) or "none"
        return (
            f"IDCODE mismatch: {entry.id} ({entry.board}) is registered at "
            f"{entry.usb_path} but the cable answered {seen}"
        )
    if not candidates:
        seen = ", ".join(d.idcode for d in cable.devices) or "none"
        return (
            f"case 7: IDCODE {seen} on {cable.name} belongs to no known board"
        )
    return None


def scan(
    cables: list[Cable],
    boards: dict[str, Board],
    inventory: Inventory,
    resolve_port: PortResolver,
) -> list[CableReport]:
    """Identifica todos os cabos do host.

    Parameters
    ----------
    cables : list of Cable
        Os cabos que o `jtagconfig` listou.
    boards : dict of {str: Board}
        As placas conhecidas.
    inventory : Inventory
        O inventário do host.
    resolve_port : callable
        Leva o `<bus>-<port>` de um cabo ao caminho estável da porta.

    Returns
    -------
    list of CableReport
        Um por cabo, ordenados pelo caminho da porta (os sem porta por
        último), para a ordem não depender da listagem do `jtagconfig`.
    """
    reports: list[CableReport] = []
    for cable in cables:
        bus = cable.bus_port
        port = resolve_port(bus) if bus else None
        candidates = tuple(
            name for name, item in boards.items() if chain_matches(item, cable)
        )
        entry = inventory.by_port(port)
        reports.append(
            CableReport(
                cable,
                port,
                candidates,
                entry,
                _problem(cable, candidates, entry),
            )
        )
    return sorted(
        reports, key=lambda r: (r.port is None, r.port or "", r.cable.name)
    )
