"""Decide which threading model of libstdc++ a project needs."""

import hashlib
from pathlib import Path
from typing import Any

SINGLE = "single"
POSIX = "posix"


def headers_digest(folder: Path) -> str:
    """Hash the headers the libstdc++ of threads is built against.

    Parameters
    ----------
    folder : Path
        The folder with the `pthread.h` of the port.

    Returns
    -------
    str
        The first 16 hexadecimal digits of the SHA-256 of the names and
        contents of its headers.

    Raises
    ------
    ValueError
        The folder has no `pthread.h`.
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
    """Find the `pthread.h` folder of a project that wants threads.

    Without `toolchain.threads`, a C++ project of FreeRTOS whose include
    folders have the `pthread.h` of the port gets the `posix` model, if
    the machine can generate libraries.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        The project's `toolchain:` config section, with `libs_cache`
        already resolved.
    folders : list of Path
        The include folders of the project.

    Returns
    -------
    Path or None
        The folder of `pthread.h`, or None for the model without
        threads.

    Raises
    ------
    ValueError
        `toolchain.threads` is neither `single` nor `posix`, or is
        `posix` without a `pthread.h` or without the generator.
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
