"""Walk the files of a repository that belong to it.

The checks that read a whole repository (`tree_check`, `vhdl_style`)
share this walk, so they agree on what is part of the repository: it
leaves out hidden folders, build output, third-party code in `vendor`
and any folder that is a repository of its own (a submodule), whose
files are checked in its own repository. A submodule is recognized by
its path in `.gitmodules` (so a clone without `.git`, such as a copy
made by rsync, still leaves it out) and by a `.git` entry in the folder.
"""

import configparser
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import yaml

_NOT_SOURCES = frozenset(
    {
        "build",
        "sim_build",
        "__pycache__",
        "node_modules",
        "output_files",
        "db",
        "incremental_db",
    }
)


def tree_config(root: Path) -> dict[str, Any]:
    """Read the `tree` section of the repository's `paths.yaml`.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    dict of str to Any
        The section, or an empty mapping when the file or the section
        is absent.
    """
    manifest = root / "paths.yaml"
    if not manifest.is_file():
        return {}
    data = yaml.safe_load(manifest.read_text())
    if not isinstance(data, dict):
        return {}
    section = cast("dict[str, Any]", data).get("tree")
    if not isinstance(section, dict):
        return {}
    return cast("dict[str, Any]", section)


def _submodule_sections(root: Path) -> list[dict[str, str]]:
    """Read the sections of the `.gitmodules` of a root.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    list of dict of {str: str}
        The keys of each section; empty when there is no `.gitmodules`
        or it cannot be read.
    """
    gitmodules = root / ".gitmodules"
    if not gitmodules.is_file():
        return []
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(gitmodules.read_text())
    except configparser.Error:
        return []
    return [dict(parser.items(name)) for name in parser.sections()]


def _module_path(section: dict[str, str]) -> str:
    """Normalize the `path` of a section of `.gitmodules`."""
    return Path(section["path"]).as_posix().strip("/")


def submodule_paths(root: Path) -> frozenset[str]:
    """Read the submodule paths declared in the `.gitmodules` of a root.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    frozenset of str
        The paths, relative to the root and with `/` separators; empty
        when there is no `.gitmodules` or it cannot be read.
    """
    return frozenset(
        _module_path(section)
        for section in _submodule_sections(root)
        if "path" in section
    )


def submodule_urls(root: Path) -> dict[str, str]:
    """Read the address of each submodule of a root.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    dict of {str: str}
        The address by submodule path; a section without a `path` or a
        `url` is left out.
    """
    return {
        _module_path(section): section["url"]
        for section in _submodule_sections(root)
        if "path" in section and "url" in section
    }


def directories(root: Path, under: str = ".") -> Iterator[Path]:
    """Walk the folders of the repository that belong to it.

    Parameters
    ----------
    root : Path
        The repository root.
    under : str, optional
        The folder, relative to the root, where the walk starts; the
        root itself by default. Submodules are always matched against
        the root.

    Yields
    ------
    Path
        Each folder, below the starting folder.
    """
    modules = submodule_paths(root)
    for current, names, _ in os.walk(root / under):
        here = Path(current)
        names[:] = sorted(
            name
            for name in names
            if not name.startswith(".")
            and name not in _NOT_SOURCES
            and name != "vendor"
            and not (here / name / ".git").exists()
            and (here / name).relative_to(root).as_posix() not in modules
        )
        for name in names:
            yield here / name


def list_files(root: Path, suffix: str, under: str = ".") -> Iterator[Path]:
    """List the files with a suffix in the folders of the repository.

    Parameters
    ----------
    root : Path
        The repository root.
    suffix : str
        The file name ending, such as `.vhd`.
    under : str, optional
        The folder, relative to the root, where the listing starts; the
        root itself by default.

    Yields
    ------
    Path
        Each file found, including the ones in the starting folder.
    """
    start = root / under
    if not start.is_dir():
        return
    for folder in (start, *directories(root, under)):
        for entry in sorted(folder.iterdir()):
            if entry.is_file() and entry.name.endswith(suffix):
                yield entry


def nested_submodule_paths(root: Path) -> frozenset[str]:
    """Read the submodule paths of a root and of those below it.

    A project whose only submodule is the `Platform` reaches the modules
    through the `.gitmodules` of the `Platform`, as `Platform/Core`; a
    project that lists the modules itself has them at `Core`.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    frozenset of str
        The paths, relative to the root and with `/` separators, at any
        depth, of the submodules a `.gitmodules` lists; empty when there
        is none.
    """
    found: set[str] = set()
    pending = [""]
    while pending:
        prefix = pending.pop()
        base = root / prefix
        for path in submodule_paths(base):
            full = f"{prefix}/{path}".lstrip("/")
            found.add(full)
            pending.append(full)
    return frozenset(found)


def module_folder(root: Path, name: str) -> Path:
    """Find the folder of a module in a project.

    Parameters
    ----------
    root : Path
        The project root.
    name : str
        The module, such as `Core` or `Memory`.

    Returns
    -------
    Path
        `<root>/<name>` when it exists, else `<root>/Platform/<name>`
        when that exists, else `<root>/<name>`.
    """
    direct = root / name
    nested = root / "Platform" / name
    return nested if not direct.is_dir() and nested.is_dir() else direct
