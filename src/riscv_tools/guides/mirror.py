"""Tira `tree.guides.exclude` de ferramentas sem opção para isso."""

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
    """Transforma um glob numa expressão regular que o `deptry` entende.

    Parameters
    ----------
    glob : str
        Um glob de `tree.guides.exclude`, em que `*` atravessa `/`.

    Returns
    -------
    str
        A expressão ancorada, sem as construções que só o Python lê (o
        `deptry` a compila em Rust).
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
    """Diz se um dos globs nomeia um arquivo."""
    return any(fnmatch.fnmatch(path, glob) for glob in globs)


def _python_files(root: Path) -> list[str]:
    """Lista os Python que uma ferramenta acharia a partir da raiz."""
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
    """Copia o Python do repositório sem os arquivos excluídos.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    Path or None
        A pasta da cópia, dentro da pasta temporária e com o nome do
        repositório; None quando nenhum glob exclui um arquivo Python.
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
