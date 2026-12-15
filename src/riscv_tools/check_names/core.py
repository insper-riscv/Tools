"""Find the refused names in texts and in the files of a repository."""

import fnmatch
from pathlib import Path
from typing import NamedTuple, cast

import yaml

from riscv_tools.check_names.rules import RULES
from riscv_tools.guides.files import git_files

# Pastas de terceiros e o que descreve execuções já feitas.
_ALWAYS_SKIPPED = ("*/vendor/*", "vendor/*", "*.lock")


class Finding(NamedTuple):
    """A refused name in a file.

    Parameters
    ----------
    path : str
        The file, relative to the root.
    line : int
        The line, from 1.
    found : str
        The text refused.
    replacement : str
        What to write instead.
    """

    path: str
    line: int
    found: str
    replacement: str

    def __str__(self) -> str:
        """Say where the name is and what takes its place."""
        return (
            f"{self.path}:{self.line}: {self.found.strip()!r}: "
            f"use {self.replacement}"
        )


def findings(text: str, path: str) -> list[Finding]:
    """List the refused names of a text.

    Parameters
    ----------
    text : str
        The content of the file.
    path : str
        The file, whose suffix picks the rules.

    Returns
    -------
    list of Finding
        In order of line.
    """
    suffix = Path(path).suffix.lower()
    rules = [r for r in RULES if not r.suffixes or suffix in r.suffixes]
    return [
        Finding(path, number, match[0], rule.replacement)
        for number, line in enumerate(text.splitlines(), 1)
        for rule in rules
        for match in rule.pattern.finditer(line)
    ]


def refuse(path: Path) -> None:
    """Stop the reading of a configuration file that has a refused name.

    Parameters
    ----------
    path : pathlib.Path
        The platform or configuration file.

    Raises
    ------
    ValueError
        With each refused name and what to write instead.
    """
    if not path.is_file():
        return
    found = findings(path.read_text(encoding="utf-8"), str(path))
    if found:
        raise ValueError("; ".join(str(item) for item in found))


def _excluded(root: Path) -> list[str]:
    """Read `tree.check_names.exclude` of `paths.yaml`."""
    manifest = root / "paths.yaml"
    if not manifest.is_file():
        return []
    section: object = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    for key in ("tree", "check_names", "exclude"):
        if not isinstance(section, dict):
            return []
        section = cast("dict[str, object]", section).get(key)
    if not isinstance(section, list):
        return []
    return [str(glob) for glob in cast("list[object]", section)]


def check(root: Path) -> list[Finding]:
    """List the refused names of the files git tracks in a repository.

    Submodules are checked in their own repositories. `.github/`, vendor
    code, lock files and binary files are left out, and so is what
    `tree.check_names.exclude` of `paths.yaml` names.

    Parameters
    ----------
    root : pathlib.Path
        The repository root.

    Returns
    -------
    list of Finding
        In order of file and line.
    """
    skipped = (".github/*", *_ALWAYS_SKIPPED, *_excluded(root))
    found: list[Finding] = []
    for name in sorted(git_files(root)):
        path = root / name
        if any(fnmatch.fnmatch(name, glob) for glob in skipped):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        found += findings(text, name)
    return found
