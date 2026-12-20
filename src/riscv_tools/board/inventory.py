"""O inventário das placas de um host.

```yaml
host: ws                       # opcional, padrão: hostname curto
lock_dir: /tmp                 # opcional, padrão: /tmp
boards:
- {id: de0-cv-ws, board: de0-cv, usb_path: "pci-0000:00:14.0-usb-0:2"}
- {id: de2-115-ws, board: de2-115, usb_path: "pci-0000:00:14.0-usb-0:3"}
```

O arquivo é `~/.config/riscv-tools/boards.yaml` ou, para todos os
usuários, `/etc/riscv-tools/boards.yaml`, e vale o primeiro que existir.
Um host sem o arquivo ainda identifica uma placa com uma só candidata e
tira o arquivo de trava da placa e do host.
"""

import os
import socket
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.board.errors import BoardError

_DEFAULTS_FILE = Path(__file__).with_name("inventory_defaults.yaml")
DEFAULT_LOCK_DIR = Path(
    cast(
        "dict[str, str]",
        yaml.safe_load(_DEFAULTS_FILE.read_text(encoding="utf-8")),
    )["lock_dir"]
)
USER_FILE = Path("~/.config/riscv-tools/boards.yaml")
SYSTEM_FILE = Path("/etc/riscv-tools/boards.yaml")


@dataclass(frozen=True)
class InventoryEntry:
    """Uma placa do host, ligada à porta USB do cabo dela.

    Attributes
    ----------
    id : str
        O nome desta placa física, por exemplo `de0-cv-ws`.
    board : str
        A placa que ela é, um identificador dos pacotes de placa.
    usb_path : str or None
        O caminho estável da porta USB (`ID_PATH` do udev).
    lock_file : str or None
        Um arquivo de trava no lugar do derivado.
    """

    id: str
    board: str
    usb_path: str | None = None
    lock_file: str | None = None


@dataclass(frozen=True)
class Inventory:
    """As placas de um host e onde ficam as travas delas.

    Attributes
    ----------
    host : str
        O rótulo do host, no nome dos arquivos de trava.
    lock_dir : Path
        O diretório dos arquivos de trava.
    entries : tuple of InventoryEntry
        As placas.
    """

    host: str
    lock_dir: Path
    entries: tuple[InventoryEntry, ...] = ()

    def by_id(self, ident: str) -> InventoryEntry | None:
        """Acha uma entrada pelo id.

        Parameters
        ----------
        ident : str
            O id.

        Returns
        -------
        InventoryEntry or None
            A entrada, ou None.
        """
        return next((e for e in self.entries if e.id == ident), None)

    def by_port(self, usb_path: str | None) -> InventoryEntry | None:
        """Acha a entrada de uma porta USB.

        Parameters
        ----------
        usb_path : str or None
            O caminho estável da porta.

        Returns
        -------
        InventoryEntry or None
            A entrada, ou None (também quando o caminho é None).
        """
        if usb_path is None:
            return None
        return next((e for e in self.entries if e.usb_path == usb_path), None)

    def lock_path(self, board: str, entry: InventoryEntry | None) -> Path:
        """Dá o arquivo de trava de uma placa.

        O nome é o identificador sem hífens mais o hostname curto
        (`de0cv-D-20003267-LINUX.lock`), salvo quando o host tem duas
        placas do mesmo tipo, que então usam o id delas.

        Parameters
        ----------
        board : str
            O identificador da placa.
        entry : InventoryEntry or None
            A entrada da placa física, quando há uma.

        Returns
        -------
        Path
            O arquivo de trava.
        """
        if entry is not None and entry.lock_file:
            return Path(entry.lock_file)
        twins = [e for e in self.entries if e.board == board]
        if entry is not None and len(twins) > 1:
            return self.lock_dir / f"{entry.id}.lock"
        return self.lock_dir / f"{board.replace('-', '')}-{self.host}.lock"


def default_host() -> str:
    """Retorna o rótulo deste host.

    Returns
    -------
    str
        `RISCV_TOOLS_HOST` quando definida, ou o hostname curto.
    """
    return (
        os.environ.get("RISCV_TOOLS_HOST")
        or socket.gethostname().split(".")[0]
    )


def _entry(raw: Any) -> InventoryEntry:
    """Lê um elemento de `boards`."""
    if not isinstance(raw, dict) or "id" not in raw or "board" not in raw:
        raise BoardError("inventory: every board needs `id` and `board`")
    item = cast(dict[str, Any], raw)
    path, lock = item.get("usb_path"), item.get("lock_file")
    return InventoryEntry(
        str(item["id"]),
        str(item["board"]),
        None if path is None else str(path),
        None if lock is None else str(lock),
    )


def _require_unique(entries: Sequence[InventoryEntry]) -> None:
    """Recusa entradas que repetem um id ou um caminho de porta USB."""
    ids = [e.id for e in entries]
    ports = [e.usb_path for e in entries if e.usb_path]
    if len(set(ids)) != len(ids) or len(set(ports)) != len(ports):
        raise BoardError("inventory: an id or a usb_path appears twice")


def parse_inventory(data: Any, host: str | None = None) -> Inventory:
    """Monta um Inventory a partir do arquivo já lido.

    Parameters
    ----------
    data : Any
        O YAML lido, ou None para um arquivo vazio.
    host : str, optional
        O rótulo do host no lugar do que está no arquivo e do padrão.

    Returns
    -------
    Inventory
        O inventário.

    Raises
    ------
    BoardError
        O arquivo está malformado ou repete um id ou uma porta.
    """
    if data is not None and not isinstance(data, dict):
        raise BoardError("inventory: the file must be a mapping")
    doc = cast(dict[str, Any], data or {})
    raw = cast(list[Any], doc.get("boards") or [])
    entries = tuple(_entry(e) for e in raw)
    _require_unique(entries)
    return Inventory(
        host or str(doc.get("host") or default_host()),
        Path(str(doc.get("lock_dir", DEFAULT_LOCK_DIR))),
        entries,
    )


def load_inventory(
    path: Path | None = None, host: str | None = None
) -> Inventory:
    """Lê o inventário do host.

    Parameters
    ----------
    path : Path, optional
        O arquivo. Sem ele, o do usuário e depois o do sistema.
    host : str, optional
        O rótulo do host, que vale mais que o do arquivo.

    Returns
    -------
    Inventory
        O inventário, vazio quando não há arquivo.
    """
    candidates: list[Path] = (
        [path] if path else [USER_FILE.expanduser(), SYSTEM_FILE]
    )
    for candidate in candidates:
        if candidate.is_file():
            data = yaml.safe_load(candidate.read_text(encoding="utf-8"))
            return parse_inventory(data, host)
    return parse_inventory({}, host)


def dump_inventory(inventory: Inventory) -> str:
    """Escreve o inventário como YAML.

    Parameters
    ----------
    inventory : Inventory
        O inventário.

    Returns
    -------
    str
        O texto do arquivo.
    """
    boards: list[dict[str, str]] = []
    for e in inventory.entries:
        row = {"id": e.id, "board": e.board}
        if e.usb_path:
            row["usb_path"] = e.usb_path
        if e.lock_file:
            row["lock_file"] = e.lock_file
        boards.append(row)
    doc = {
        "host": inventory.host,
        "lock_dir": str(inventory.lock_dir),
        "boards": boards,
    }
    return yaml.safe_dump(doc, sort_keys=False, default_flow_style=False)
