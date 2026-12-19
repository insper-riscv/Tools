"""Leave `tree.guides.exclude` out of tools that lack a flag."""

import fnmatch
import os
import re
import shutil
from pathlib import Path

from riscv_tools.guides.files import excluded_globs
from riscv_tools.guides.model import Context

# O que o `codeclone` também lê da raiz.
_ROOT_FILES = ("codeclone.baseline.json", "pyproject.toml")


def glob_regex(glob: str) -> str:
    """Turn a glob into a regular expression `deptry` understands.

    Parameters
    ----------
    glob : str
        A glob of `tree.guides.exclude`, where `*` also crosses `/`.

    Returns
    -------
    str
        The anchored expression, without the constructs only Python
        reads (`deptry` compiles it in Rust).
    """
    words = {"*": ".*", "?": "."}
    parts = re.split(r"(\*|\?|\[[^\]]+\])", glob)
    body = "".join(
        words.get(part)
        or (
            part.replace("[!", "[^", 1)
            if part.startswith("[") and part.endswith("]")
            else re.escape(part)
        )
        for part in parts
    )
    return f"^{body}$"


def _excluded(path: str, globs: list[str]) -> bool:
    """Tell whether one of the globs names a file."""
    return any(fnmatch.fnmatch(path, glob) for glob in globs)


def _python_files(root: Path) -> list[str]:
    """List the Python files a tool that walks the root would find."""
    found: list[str] = []
    for current, folders, names in os.walk(root):
        folders[:] = [
            name
            for name in folders
            if not name.startswith(".") and name != "node_modules"
        ]
        here = Path(current).relative_to(root)
        found.extend(
            (here / name).as_posix()
            for name in names
            if name.endswith(".py") and (Path(current) / name).is_file()
        )
    return found


def mirror_without(ctx: Context) -> Path | None:
    """Copy the Python of the repository without the excluded files.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    Path or None
        The folder of the copy, in the scratch folder and with the name
        of the repository; None when no glob excludes a Python file.
    """
    globs = excluded_globs(ctx.root)
    if not globs:
        return None
    files = _python_files(ctx.root)
    kept = [path for path in files if not _excluded(path, globs)]
    if len(kept) == len(files):
        return None
    mirror = ctx.scratch / "mirror" / ctx.root.resolve().name
    mirror.mkdir(parents=True, exist_ok=True)
    present = [name for name in _ROOT_FILES if (ctx.root / name).is_file()]
    for path in [*kept, *present]:
        target = mirror / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ctx.root / path, target)
    return mirror
