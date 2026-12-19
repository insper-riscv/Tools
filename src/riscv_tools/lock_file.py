"""Abre um arquivo de trava que outros usuários do computador alcançam.

As travas ficam numa pasta compartilhada, onde outra pessoa pode plantar
um link ou um FIFO no nome de uma trava. Só um arquivo comum é aberto.
O módulo é usado pela trava das placas e pela do Quartus e não importa
nenhum dos dois pacotes.
"""

import errno
import os
import stat
from pathlib import Path


class NotALockError(RuntimeError):
    """O nome da trava é um link ou algo que não é um arquivo comum."""


def open_plain(path: Path, flags: int) -> int:
    """Abre um arquivo comum sem seguir links.

    Parameters
    ----------
    path : Path
        O arquivo.
    flags : int
        As opções de `os.open`.

    Returns
    -------
    int
        O descritor, que quem chama fecha.

    Raises
    ------
    NotALockError
        Se o caminho é um link ou não é um arquivo comum.
    OSError
        Se o arquivo não abre por outro motivo, como não existir.
    """
    message = f"lock {path} is not a regular file; remove it"
    try:
        fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o666)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENXIO, errno.EISDIR):
            raise NotALockError(message) from error
        raise
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise NotALockError(message)
    return fd


def open_lock(path: Path) -> int:
    """Abre uma trava, só para leitura quando não dá para escrever.

    O arquivo é criado quando não existe.

    Parameters
    ----------
    path : Path
        O arquivo da trava.

    Returns
    -------
    int
        O descritor, para o `flock`; quem chama fecha.

    Raises
    ------
    NotALockError
        Se o caminho é um link ou não é um arquivo comum.
    """
    try:
        return open_plain(path, os.O_RDWR | os.O_CREAT)
    except PermissionError:
        return open_plain(path, os.O_RDONLY)
