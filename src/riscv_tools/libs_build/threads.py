"""Decide de que modelo de threads da libstdc++ um projeto precisa."""

import hashlib
from pathlib import Path
from typing import Any

SINGLE = "single"
POSIX = "posix"


def headers_digest(folder: Path) -> str:
    """Resume os cabeçalhos usados pela libstdc++ com threads.

    Parameters
    ----------
    folder : Path
        A pasta com o `pthread.h` do port.

    Returns
    -------
    str
        Os 16 primeiros dígitos hexadecimais do SHA-256 dos nomes e do
        conteúdo dos cabeçalhos da pasta.

    Raises
    ------
    ValueError
        A pasta não tem `pthread.h`.
    """
    if not (folder / "pthread.h").is_file():
        raise ValueError(f"{folder} has no pthread.h")
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*.h")):
        digest.update(path.relative_to(folder).as_posix().encode("utf-8"))
        digest.update(b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()[:16]


def pthread_include(
    toolchain_cfg: dict[str, Any], folders: list[Path]
) -> Path | None:
    """Acha a pasta do `pthread.h` de um projeto que quer threads.

    Sem `toolchain.threads`, um projeto C++ de FreeRTOS cujas pastas de
    include têm o `pthread.h` do port ganha o modelo `posix`, se a
    máquina puder gerar bibliotecas.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto, com
        `libs_cache` já resolvido.
    folders : list of Path
        As pastas de include do projeto.

    Returns
    -------
    Path or None
        A pasta do `pthread.h`, ou None para o modelo sem threads.

    Raises
    ------
    ValueError
        `toolchain.threads` não é `single` nem `posix`, ou é `posix` sem
        um `pthread.h` ou sem o gerador.
    """
    asked = toolchain_cfg.get("threads")
    if asked not in (None, SINGLE, POSIX):
        raise ValueError(
            f"toolchain.threads must be {SINGLE} or {POSIX}, got {asked!r}"
        )
    if asked == SINGLE:
        return None
    found = next((f for f in folders if (f / "pthread.h").is_file()), None)
    usable = bool(toolchain_cfg.get("libs_cache"))
    if asked == POSIX:
        if found is None:
            raise ValueError(
                "toolchain.threads: posix needs a pthread.h in "
                "paths.include_dir or paths.include_dirs"
            )
        if not usable:
            raise ValueError(
                "toolchain.threads: posix needs libs-build, its sources "
                "and toolchain.libs_cache"
            )
        return found
    freertos = any((folder / "FreeRTOS.h").is_file() for folder in folders)
    wanted = freertos and usable and bool(toolchain_cfg.get("cxx"))
    return found if wanted else None
