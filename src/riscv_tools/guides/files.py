"""List the files of a repository that each guide covers."""

import fnmatch
from pathlib import Path
from typing import cast

from riscv_tools.guides.model import LANGUAGES
from riscv_tools.process import QUICK, run_tool
from riscv_tools.repo_walk import submodule_paths, tree_config

_SUFFIXES: dict[str, tuple[str, ...]] = {
    "python": (".py",),
    "vhdl": (".vhd",),
    "c-cpp": (".c", ".h", ".cpp", ".hpp", ".cc"),
    "rust": (".rs",),
    "bash": (".sh",),
    "markdown": (".md",),
    "dart": (".dart",),
}
# The only hidden folder the organization writes code in (CI scripts).
_CI_FOLDER = ".github"
_THIRD_PARTY = frozenset(
    {"vendor", "node_modules", "build", "sim_build", "third_party"}
)


def classify(path: str) -> str | None:
    """Tell which guide covers a file.

    Parameters
    ----------
    path : str
        The path relative to the repository root, in POSIX form.

    Returns
    -------
    str or None
        The language, or None when no guide covers the file.
    """
    name = path.rsplit("/", 1)[-1]
    if name.startswith("Dockerfile"):
        return "dockerfile"
    if name == "pubspec.yaml":
        return "dart"
    for language, suffixes in _SUFFIXES.items():
        if name.endswith(suffixes):
            return language
    return None


def _guides_section(root: Path) -> dict[str, object]:
    """Read the `guides` section of the `tree` of `paths.yaml`.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    dict of str to object
        The section; empty when the repository has none.
    """
    section = tree_config(root).get("guides")
    if not isinstance(section, dict):
        return {}
    return cast("dict[str, object]", section)


def extra_arguments(root: Path) -> dict[str, list[str]]:
    """Read the arguments `paths.yaml` adds to the tools.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    dict of str to list of str
        The extra command-line arguments of each tool name.
    """
    listed = _guides_section(root).get("arguments")
    if not isinstance(listed, dict):
        return {}
    return {
        str(tool): [str(item) for item in cast("list[object]", values)]
        for tool, values in cast("dict[object, object]", listed).items()
        if isinstance(values, list)
    }


def excluded_globs(root: Path) -> list[str]:
    """Read the globs `paths.yaml` leaves out of every guide.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    list of str
        The globs; generated files and copies of other projects.
    """
    listed = _guides_section(root).get("exclude")
    if not isinstance(listed, list):
        return []
    return [str(glob) for glob in cast("list[object]", listed)]


class GitListingError(RuntimeError):
    """Git could not list the files of the repository."""


def git_files(root: Path) -> list[str]:
    """List the files git tracks in a repository.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    list of str
        The tracked paths, relative to the root.

    Raises
    ------
    GitListingError
        Git failed, such as when it refuses a folder that another user
        owns (`safe.directory`), which would otherwise look like a
        repository with nothing to check.
    """
    done = run_tool(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        check=False,
        timeout=QUICK,
    )
    if done.returncode:
        message = done.stderr.decode(errors="replace").strip()
        raise GitListingError(
            f"git ls-files failed in {root}: {message or done.returncode}"
        )
    names = done.stdout.decode(errors="replace").split("\0")
    return [name for name in names if name and (root / name).is_file()]


def _is_ours(path: str, skipped: tuple[str, ...], globs: list[str]) -> bool:
    """Tell a file of the organization from a third-party one.

    Parameters
    ----------
    path : str
        The path relative to the root.
    skipped : tuple of str
        The submodule folders.
    globs : list of str
        The globs `paths.yaml` excludes.

    Returns
    -------
    bool
        False for submodules, vendor code, build output and the files
        the globs name.
    """
    parts = path.split("/")
    hidden = parts[1:] if parts[0] == _CI_FOLDER else parts
    if any(part in _THIRD_PARTY or part.startswith(".") for part in hidden):
        return False
    if any(path.startswith(f"{folder}/") for folder in skipped):
        return False
    return not any(fnmatch.fnmatch(path, glob) for glob in globs)


def guide_files(root: Path) -> dict[str, list[str]]:
    """Group the files of the repository by the guide that covers them.

    Parameters
    ----------
    root : Path
        The repository root, with a `.git` folder.

    Returns
    -------
    dict of str to list of str
        The files of each language that has at least one, in the order
        of `LANGUAGES`.
    """
    skipped = tuple(sorted(submodule_paths(root)))
    globs = excluded_globs(root)
    grouped: dict[str, list[str]] = {}
    for path in sorted(git_files(root)):
        language = classify(path)
        if language and _is_ours(path, skipped, globs):
            grouped.setdefault(language, []).append(path)
    return {name: grouped[name] for name in LANGUAGES if name in grouped}
