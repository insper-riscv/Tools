"""Placas que o USB mostra, mas cuja cadeia JTAG ainda não se lê."""

from dataclasses import dataclass

from riscv_tools.board.scan import CableReport
from riscv_tools.board.usb import USB_BLASTER, UsbDevice
from riscv_tools.board_schema.model import Board


@dataclass(frozen=True)
class UsbOnly:
    """Uma placa vista no USB sem cadeia.

    Attributes
    ----------
    board : str
        A placa cujo pacote lista o identificador USB.
    usb_id : str
        O `vid:pid` achado pelo `lsusb`.
    state : str
        O que o pacote diz que esse identificador significa.
    """

    board: str
    usb_id: str
    state: str


def usb_only(
    boards: dict[str, Board],
    usb: list[UsbDevice],
    reports: list[CableReport],
) -> list[UsbOnly]:
    """Lista as placas do USB que nenhuma cadeia de cabo explica.

    Os identificadores USB vêm de `jtag.usb` de cada pacote, então uma
    placa nova com cabo próprio não precisa de código. O identificador
    do USB-Blaster simples não nomeia placa e é pulado. Uma placa que um
    cabo já apresenta não é listada, nem uma placa que compartilhe um
    identificador com uma dessas (as duas placas DE-SoC).

    Parameters
    ----------
    boards : dict of str to Board
        As placas conhecidas.
    usb : list of UsbDevice
        Os dispositivos que o `lsusb` listou.
    reports : list of CableReport
        Os cabos que o `jtagconfig` listou, com as placas que podem ser.

    Returns
    -------
    list of UsbOnly
        Uma por placa e identificador, na ordem das placas.
    """
    seen = {d.ident for d in usb}
    explained = {name for report in reports for name in report.candidates}
    taken = {
        item.usb_id.lower()
        for name in explained
        for item in boards[name].jtag.usb
    }
    return [
        UsbOnly(name, item.usb_id.lower(), item.state)
        for name, board in sorted(boards.items())
        if name not in explained
        for item in board.jtag.usb
        if item.usb_id.lower() in seen
        and item.usb_id.lower() not in taken | {USB_BLASTER}
    ]
