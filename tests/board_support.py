"""Apoio aos testes de identificação de placa: o host das fixtures."""

from pathlib import Path

from riscv_tools.board.inventory import Inventory, InventoryEntry
from riscv_tools.board.runtime import load_boards
from riscv_tools.board.select import Environment
from riscv_tools.jtag.hardware import parse_jtagconfig

FIXTURES = Path(__file__).parent / "fixtures"
PORTS = {
    "1-2": "pci-0000:00:14.0-usb-0:2",
    "1-3": "pci-0000:00:14.0-usb-0:3",
    "1-4": "pci-0000:00:14.0-usb-0:4",
    "1-5": "pci-0000:00:14.0-usb-0:5",
    "1-6": "pci-0000:00:14.0-usb-0:6",
    "1-9": "pci-0000:00:14.0-usb-0:9",
}


def host(
    jtagconfig: str,
    entries: tuple[InventoryEntry, ...] = (),
    *,
    extra_boards: bool = False,
    busy: frozenset[str] = frozenset(),
) -> Environment:
    """Monta o ambiente de um host a partir de uma fixture `jtagconfig`.

    Parameters
    ----------
    jtagconfig : str
        O nome do arquivo em fixtures/jtagconfig, sem `.txt`.
    entries : tuple of InventoryEntry
        O inventário do host.
    extra_boards : bool
        Conhece também uma segunda placa com o IDCODE da DE0-Nano.
    busy : frozenset of str
        Os nomes dos arquivos de lock que estão tomados.

    Returns
    -------
    Environment
        O host, com portas e locks falsos.
    """
    directories = [FIXTURES / "boards"]
    if extra_boards:
        directories.append(FIXTURES / "boards-extra")
    text = (FIXTURES / "jtagconfig" / f"{jtagconfig}.txt").read_text()
    return Environment(
        load_boards(directories),
        Inventory("ws", Path("/locks"), entries),
        parse_jtagconfig(text),
        PORTS.get,
        lambda path: path.name not in busy,
    )
