"""A trava de uma placa, mantida numa sessão com o dono registrado.

Há um arquivo de trava por placa, tomado com `flock`. É o mesmo arquivo
que os agentes e o runner do Tests já tomam com o comando `flock`
(`/tmp/de0cv-<host>.lock`), de modo que todo usuário de uma placa espera
pelos outros. Quem segura a trava escreve no arquivo quem é, para ser
mostrado a quem achar a placa ocupada.
"""

import fcntl
import getpass
import json
import os
import socket
import sys
import time
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

from riscv_tools.board.errors import BoardBusyError, BoardError
from riscv_tools.lock_file import NotALockError, open_lock, open_plain

DEFAULT_WAIT_S = 4 * 3600
POLL_S = 5.0


@dataclass(frozen=True)
class LockOwner:
    """Quem segura uma trava, como escrito no arquivo de trava.

    Attributes
    ----------
    host : str
        A máquina.
    user : str
        O usuário.
    pid : int
        O processo.
    command : str
        A linha de comando dele.
    since : str
        Quando tomou a trava, em UTC ISO 8601.
    """

    host: str
    user: str
    pid: int
    command: str
    since: str


def current_owner() -> LockOwner:
    """Descreve este processo como dono de uma trava.

    Returns
    -------
    LockOwner
        Este processo.
    """
    return LockOwner(
        socket.gethostname(),
        getpass.getuser(),
        os.getpid(),
        " ".join(sys.argv),
        time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )


def read_owner(path: Path) -> LockOwner | None:
    """Lê o dono registrado num arquivo de trava.

    Parameters
    ----------
    path : Path
        O arquivo de trava.

    Returns
    -------
    LockOwner or None
        O dono, ou None quando o arquivo está vazio, ausente ou foi
        escrito por outro programa (um `flock` simples não registra
        nada). Um link ou algo que não seja arquivo comum não é lido.
    """
    try:
        with os.fdopen(open_plain(path, os.O_RDONLY), "rb") as handle:
            return LockOwner(**json.loads(handle.read()))
    except NotALockError, OSError, ValueError, TypeError:
        return None


def is_free(path: Path) -> bool:
    """Diz se ninguém segura a trava agora.

    Nada é criado, e um arquivo de trava que não existe está livre.

    Parameters
    ----------
    path : Path
        O arquivo de trava.

    Returns
    -------
    bool
        Verdadeiro quando a trava pôde ser tomada (e foi logo solta).

    Raises
    ------
    BoardError
        O caminho é um link ou algo que não é um arquivo comum.
    """
    try:
        fd = open_plain(path, os.O_RDONLY)
    except FileNotFoundError:
        return True
    except NotALockError as error:
        raise BoardError(str(error)) from error
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    finally:
        os.close(fd)
    return True


class BoardLock:
    """A trava exclusiva de uma placa, como gerenciador de contexto.

    Nada é tomado antes do `acquire`.

    Parameters
    ----------
    path : Path
        O arquivo de trava.
    wait_s : float
        Quanto esperar por uma trava ocupada. 0 falha na hora.
    poll_s : float
        A pausa entre tentativas.
    """

    def __init__(
        self,
        path: Path,
        wait_s: float = 0,
        poll_s: float = POLL_S,
    ) -> None:
        self.path = path
        self.wait_s = wait_s
        self.poll_s = poll_s
        self._fd: int | None = None

    def acquire(self) -> None:
        """Toma a trava e registra este processo como dono.

        Raises
        ------
        BoardBusyError
            A trava ficou ocupada durante toda a espera, e a mensagem
            nomeia o dono.
        BoardError
            O caminho é um link ou algo que não é um arquivo comum.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = open_lock(self.path)
        except NotALockError as error:
            raise BoardError(str(error)) from error
        deadline = time.monotonic() + self.wait_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    raise BoardBusyError(self._busy_message()) from None
                time.sleep(self.poll_s)
        self._fd = fd
        self._record()

    def _record(self) -> None:
        """Escreve o dono no arquivo, quando ele é gravável."""
        if self._fd is None:
            return
        try:
            os.ftruncate(self._fd, 0)
            text = json.dumps(asdict(current_owner())).encode()
            os.pwrite(self._fd, text, 0)
        except OSError:
            return

    def _busy_message(self) -> str:
        """Diz quem segura a trava."""
        owner = read_owner(self.path)
        who = (
            f"{owner.user}@{owner.host} (pid {owner.pid}, since "
            f"{owner.since}): {owner.command}"
            if owner
            else "an owner that did not record itself (a plain flock)"
        )
        return f"lock {self.path} is busy, held by {who}"

    def release(self) -> None:
        """Apaga o dono e solta a trava."""
        if self._fd is None:
            return
        with suppress(OSError):
            os.ftruncate(self._fd, 0)
        os.close(self._fd)
        self._fd = None

    def __enter__(self) -> Self:
        """Toma a trava.

        Returns
        -------
        BoardLock
            Esta trava, já tomada.
        """
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Solta a trava."""
        self.release()
