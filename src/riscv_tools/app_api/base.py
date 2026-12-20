"""A cópia local da base, o `Platform` e os quatro módulos."""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from riscv_tools.app_api.envelope import ApiError
from riscv_tools.catalog_location import PLATFORM_FOLDER
from riscv_tools.new_project.fetch import (
    DEFAULT_SOURCE,
    MODULES,
    fetch_workspace,
)
from riscv_tools.process import (
    ToolRefusedError,
    ToolTimeoutError,
    clean_environment,
    run_tool,
)

BASE_ENV = "RISCV_TOOLS_BASE"
_REMOTE_TIMEOUT_S = 30


def default_base() -> Path:
    """Dá a pasta da cópia quando nenhuma é informada.

    Returns
    -------
    Path
        `RISCV_TOOLS_BASE` ou, sem ela, `riscv-tools/base` na pasta de
        cache do usuário.
    """
    named = os.environ.get(BASE_ENV)
    if named:
        return Path(named)
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "riscv-tools" / "base"


def _git(folder: Path, *args: str) -> str | None:
    """Faz uma consulta `git` e dá None quando ela não responde."""
    try:
        done = run_tool(
            ["git", "-C", str(folder), *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=_REMOTE_TIMEOUT_S,
            env={**clean_environment(), "GIT_TERMINAL_PROMPT": "0"},
        )
    except (
        OSError,
        subprocess.SubprocessError,
        ToolRefusedError,
        ToolTimeoutError,
    ):
        return None
    return done.stdout.strip()


def commit_of(folder: Path) -> str | None:
    """Dá o commit de um checkout, ou None quando não há."""
    if not (folder / ".git").exists():
        return None
    return _git(folder, "rev-parse", "HEAD")


def present(base: Path) -> bool:
    """Diz se uma pasta tem uma cópia da base."""
    return commit_of(base / PLATFORM_FOLDER) is not None


def require(base: Path) -> Path:
    """Dá a cópia da base ou avisa que não há nenhuma.

    Parameters
    ----------
    base : Path
        Pasta da cópia.

    Returns
    -------
    Path
        A mesma pasta.

    Raises
    ------
    ApiError
        `base_missing` quando a pasta não tem cópia.
    """
    if not present(base):
        raise ApiError(
            "base_missing", f"{base} has no copy of the base; fetch it first"
        )
    return base


def status(base: Path, *, remote: bool) -> dict[str, Any]:
    """Descreve a cópia da base.

    Parameters
    ----------
    base : Path
        Pasta da cópia.
    remote : bool
        Pergunta ao remoto o commit atual dele.

    Returns
    -------
    dict of {str: Any}
        Os campos do contrato, nulos quando não há cópia.
    """
    platform = base / PLATFORM_FOLDER
    found: dict[str, Any] = {
        "path": str(base.resolve()),
        "present": present(base),
        "source": None,
        "platform_commit": None,
        "modules": {},
        "remote_commit": None,
        "update_available": None,
    }
    if not found["present"]:
        return found
    source = _git(platform, "remote", "get-url", "origin")
    commit = commit_of(platform)
    found["source"] = source
    found["platform_commit"] = commit
    found["modules"] = {name: commit_of(base / name) for name in MODULES}
    if remote and source:
        listed = _git(platform, "ls-remote", "--", source, "HEAD")
        if listed:
            found["remote_commit"] = listed.split()[0]
            found["update_available"] = found["remote_commit"] != commit
    return found


def fetch(base: Path, source: str = DEFAULT_SOURCE) -> None:
    """Baixa uma nova cópia da base.

    Parameters
    ----------
    base : Path
        Pasta a criar.
    source : str
        Endereço do repositório `Platform`.

    Raises
    ------
    ApiError
        `exists` quando a pasta já existe.
    """
    if base.exists():
        raise ApiError("exists", f"{base} already exists; use base update")
    partial = base.with_name(f"{base.name}.partial")
    shutil.rmtree(partial, ignore_errors=True)
    try:
        fetch_workspace(source, partial)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    partial.rename(base)


def update(base: Path) -> None:
    """Substitui a cópia da base pela atual.

    A nova cópia é baixada ao lado da antiga e trocada no fim, de modo
    que uma falha mantém a cópia antiga.

    Parameters
    ----------
    base : Path
        Pasta da cópia.

    Raises
    ------
    ApiError
        `base_missing` quando não há cópia.
    """
    require(base)
    source = _git(base / PLATFORM_FOLDER, "remote", "get-url", "origin")
    new = base.with_name(f"{base.name}.new")
    old = base.with_name(f"{base.name}.old")
    shutil.rmtree(new, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    fetch(new, source or DEFAULT_SOURCE)
    base.rename(old)
    try:
        new.rename(base)
    except OSError:
        old.rename(base)
        raise
    shutil.rmtree(old)


def copy_base(base: Path, workspace: Path) -> None:
    """Cria o workspace de um projeto a partir da cópia da base.

    Parameters
    ----------
    base : Path
        Pasta da cópia.
    workspace : Path
        Pasta a criar.

    Raises
    ------
    ApiError
        `base_missing` quando não há cópia.
    """
    shutil.copytree(require(base), workspace, symlinks=True)
