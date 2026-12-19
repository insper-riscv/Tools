"""The local copy of the base: the `Platform` and the four modules."""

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
    """Give the folder of the copy when none is named.

    Returns
    -------
    Path
        `RISCV_TOOLS_BASE`, else `riscv-tools/base` in the cache folder
        of the user.
    """
    named = os.environ.get(BASE_ENV)
    if named:
        return Path(named)
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "riscv-tools" / "base"


def _git(folder: Path, *args: str) -> str | None:
    """Run a `git` query, giving None when it cannot answer."""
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
    """Give the commit of a checkout, None when there is none."""
    if not (folder / ".git").exists():
        return None
    return _git(folder, "rev-parse", "HEAD")


def present(base: Path) -> bool:
    """Tell whether a folder holds a copy of the base."""
    return commit_of(base / PLATFORM_FOLDER) is not None


def require(base: Path) -> Path:
    """Give the copy of the base, or say that there is none.

    Parameters
    ----------
    base : Path
        Folder of the copy.

    Returns
    -------
    Path
        The same folder.

    Raises
    ------
    ApiError
        `base_missing` when the folder holds no copy.
    """
    if not present(base):
        raise ApiError(
            "base_missing", f"{base} has no copy of the base; fetch it first"
        )
    return base


def status(base: Path, *, remote: bool) -> dict[str, Any]:
    """Describe the copy of the base.

    Parameters
    ----------
    base : Path
        Folder of the copy.
    remote : bool
        Ask the remote for its current commit.

    Returns
    -------
    dict of {str: Any}
        The fields of the contract; without a copy they are null.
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
    """Download a new copy of the base.

    Parameters
    ----------
    base : Path
        Folder to create.
    source : str
        Address of the `Platform` repository.

    Raises
    ------
    ApiError
        `exists` when the folder already exists.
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
    """Replace the copy of the base by the current one.

    The new copy is downloaded beside the old one and swapped in at the
    end, so a failure keeps the old copy.

    Parameters
    ----------
    base : Path
        Folder of the copy.

    Raises
    ------
    ApiError
        `base_missing` when there is no copy.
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
    """Make the workspace of a project from the copy of the base.

    Parameters
    ----------
    base : Path
        Folder of the copy.
    workspace : Path
        Folder to create.

    Raises
    ------
    ApiError
        `base_missing` when there is no copy.
    """
    shutil.copytree(require(base), workspace, symlinks=True)
