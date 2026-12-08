"""Relata o que há no espaço de trabalho original e não vai junto.

O projeto novo parte de uma cópia limpa da base; o que a pessoa mudou
nos módulos, ou pôs ao lado deles, é só relatado.
"""

import subprocess
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.catalog_location import PLATFORM_FOLDER
from riscv_tools.migrate.pending import Pending, keep
from riscv_tools.new_project.fetch import MODULES
from riscv_tools.new_project.register import PATHS_FILE
from riscv_tools.process import QUICK, run_tool

_FOLDERS = (PLATFORM_FOLDER, *MODULES)
_EXPECTED = (
    *_FOLDERS,
    "src",
    PATHS_FILE,
    "build",
    "logs",
    ".git",
    ".gitmodules",
    ".gitignore",
)


def _git(folder: Path, *args: str) -> str | None:
    """Consulta o `git` sem escrever no repositório."""
    if not (folder / ".git").exists():
        return None
    try:
        done = run_tool(
            ["git", "--no-optional-locks", "-C", str(folder), *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=QUICK,
        )
    except OSError, subprocess.SubprocessError:
        return None
    return done.stdout.strip()


def _note(code: str, message: str, severity: str = "warning") -> Pending:
    """Escreve uma pendência sobre o espaço de trabalho."""
    return Pending(code, message, severity=severity, options=(keep("seen"),))


def _modules(old: Path, new: Path) -> list[Pending]:
    """Compara os módulos do original com os da base nova."""
    changed = [m for m in _FOLDERS if _git(old / m, "status", "--porcelain")]
    other = [
        m
        for m in _FOLDERS
        if _git(old / m, "rev-parse", "HEAD")
        != _git(new / m, "rev-parse", "HEAD")
    ]
    found: list[Pending] = []
    if changed:
        found.append(
            _note(
                "modules_changed",
                f"local changes in {', '.join(changed)} were not carried",
            )
        )
    if other:
        found.append(
            _note(
                "base_version",
                f"the new project has another version of {', '.join(other)}",
                "note",
            )
        )
    return found


def _extra(old: Path, platform: Path, carried: list[Path]) -> list[str]:
    """Lista os arquivos que a pessoa pôs no espaço de trabalho."""
    found = [
        entry.name
        for entry in sorted(old.iterdir())
        if entry.name not in _EXPECTED
        and not any(folder.parts[0] == entry.name for folder in carried)
    ]
    source = old / "src"
    found += [
        path.relative_to(old).as_posix()
        for path in sorted(source.glob("*/*"))
        if path != old / platform
    ]
    return found


def _components(old: Path, own: tuple[str, ...]) -> list[str]:
    """Lista os componentes de `paths.yaml` fora da plataforma."""
    path = old / PATHS_FILE
    if not path.is_file():
        return []
    data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    provides: Any = cast("dict[str, Any]", data or {}).get("provides")
    return [n for n in cast("dict[str, Any]", provides or {}) if n not in own]


def reports(
    old: Path,
    new: Path,
    platform: Path,
    own: tuple[str, ...],
    carried: list[Path],
) -> list[Pending]:
    """Relata o que do espaço de trabalho original não foi levado.

    Parameters
    ----------
    old : Path
        O espaço de trabalho original.
    new : Path
        O novo.
    platform : Path
        A pasta da plataforma original, a partir do espaço de trabalho.
    own : tuple of str
        Os componentes de `paths.yaml` da plataforma original.
    carried : list of Path
        As pastas que a migração já levou.

    Returns
    -------
    list of Pending
        O que a pessoa precisa saber.
    """
    found = _modules(old, new)
    extra = _extra(old, platform, carried)
    if extra:
        found.append(
            _note(
                "workspace_files",
                f"not carried from {old.name}/: {', '.join(extra)}",
            )
        )
    components = _components(old, own)
    if components:
        found.append(
            _note(
                "components",
                f"components of {PATHS_FILE} not carried: "
                f"{', '.join(components)}",
            )
        )
    return found
