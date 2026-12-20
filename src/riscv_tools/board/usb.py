"""Visões só de leitura do barramento USB e dos processos do host.

As duas são injetadas nos chamadores como funções simples, de modo que
os testes usam dados falsos no lugar do host real.
"""

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.process import QUICK, run_tool

USB_BLASTER = "09fb:6001"
USB_BLASTER_II_COLD = "09fb:6010"
USB_BLASTER_II_WARM = "09fb:6810"
ARDUINO_MKR_VIDOR = "2341:8056"

_LSUSB = re.compile(
    r"^Bus (\d+) Device (\d+): ID ([0-9a-f]{4}:[0-9a-f]{4})\s*(.*)$"
)
_QUARTUS_USERS = ("quartus_pgm", "quartus_stp")
_SYS_USB = Path("/sys/bus/usb/devices")


@dataclass(frozen=True)
class UsbDevice:
    """Uma linha do `lsusb`.

    Attributes
    ----------
    ident : str
        O par `vendor:product` em minúsculas.
    description : str
        O texto que o `lsusb` imprime depois dele.
    """

    ident: str
    description: str


def parse_lsusb(text: str) -> list[UsbDevice]:
    """Interpreta a saída do `lsusb`.

    Parameters
    ----------
    text : str
        A saída padrão do `lsusb`.

    Returns
    -------
    list of UsbDevice
        Um por linha de dispositivo, na ordem impressa.
    """
    found: list[UsbDevice] = []
    for line in text.splitlines():
        match = _LSUSB.match(line.strip())
        if match:
            found.append(UsbDevice(match.group(3), match.group(4).strip()))
    return found


def read_usb() -> list[UsbDevice]:
    """Roda o `lsusb`.

    Returns
    -------
    list of UsbDevice
        Os dispositivos, ou nenhum quando o `lsusb` não está instalado.
    """
    if shutil.which("lsusb") is None:
        return []
    out = run_tool(
        ["lsusb"], check=False, capture_output=True, text=True, timeout=QUICK
    )
    return parse_lsusb(out.stdout)


def port_path(bus_port: str) -> str | None:
    """Retorna o caminho estável da porta USB de um dispositivo.

    O `ID_PATH` do udev (`pci-0000:00:14.0-usb-0:2`) nomeia a porta
    física, então sobrevive a um reboot e a uma renumeração do
    `<bus>-<port>` do nome do cabo. Sem o `udevadm`, serve a posição do
    dispositivo em `/sys/devices`, com o prefixo `sys:`.

    Parameters
    ----------
    bus_port : str
        O `1-2` de `USB-Blaster [1-2]`.

    Returns
    -------
    str or None
        O caminho, ou None quando o dispositivo não está no sysfs.
    """
    node = _SYS_USB / bus_port
    if not node.exists():
        return None
    if shutil.which("udevadm") is not None:
        out = run_tool(
            ["udevadm", "info", "-q", "property", "-p", str(node)],
            check=False,
            capture_output=True,
            text=True,
            timeout=QUICK,
        ).stdout
        for line in out.splitlines():
            if line.startswith("ID_PATH="):
                return line.removeprefix("ID_PATH=")
    return "sys:" + str(node.resolve()).removeprefix("/sys/devices/")


def _argv(entry: Path) -> list[str]:
    """Lê a linha de comando de um /proc, vazia se não dá para ler."""
    try:
        raw = (entry / "cmdline").read_bytes()
    except OSError:
        return []
    return [a for a in raw.decode(errors="replace").split("\0") if a]


def list_cable_users() -> list[tuple[int, str]]:
    """Lista os processos que usam um cabo JTAG.

    Returns
    -------
    list of tuple of (int, str)
        O pid e a linha de comando de todo processo cujo programa é uma
        das ferramentas do Quartus que abrem o cabo, menos este.
    """
    users: list[tuple[int, str]] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        argv = _argv(entry)
        if argv and Path(argv[0]).name in _QUARTUS_USERS:
            users.append((int(entry.name), " ".join(argv)))
    return sorted(users)
