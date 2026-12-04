"""Leva os programas de teste do espaço de trabalho.

O `compile` e o `spike-run` procuram os programas em `paths.c_dir` e
`paths.asm_dir` do `config.yaml`, dentro do espaço de trabalho. A pasta
`tests/` e as que o projeto original nomear vão inteiras. Um arquivo que
o projeto novo já tem com outro conteúdo não é sobrescrito: o do
original fica ao lado dele, e uma pendência avisa.
"""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import yaml

from riscv_tools.catalog_location import PLATFORM_FOLDER
from riscv_tools.config_files import read_config
from riscv_tools.migrate.pending import Pending, keep
from riscv_tools.new_project.fetch import MODULES

TESTS_FOLDER = "tests"
# O nome com que fica a cópia do original num conflito; o `compile` só
# procura `src.c`, `src.cc`, `src.cpp` e `src.S`, e não a vê.
ORIGINAL_SUFFIX = ".original"
_KEYS = ("c_dir", "asm_dir")
# O que o projeto novo escreve ou copia da base por conta própria.
_NOT_PROGRAMS = (PLATFORM_FOLDER, *MODULES, "src", "build", ".git")


def _configured(config: Path) -> list[str]:
    """Lê as pastas de programas que o `config.yaml` original nomeia."""
    if not config.is_file():
        return []
    try:
        data = read_config(config)
    except OSError, ValueError, yaml.YAMLError:
        return []
    paths = cast("dict[str, object]", data.get("paths") or {})
    return [str(paths[key]) for key in _KEYS if paths.get(key)]


def _inside(workspace: Path, name: str) -> Path | None:
    """Dá a pasta, a partir do espaço de trabalho, se é da pessoa."""
    root = workspace.resolve()
    folder = (root / name).resolve()
    if folder == root or not folder.is_relative_to(root):
        return None
    relative = folder.relative_to(root)
    return None if relative.parts[0] in _NOT_PROGRAMS else relative


def program_folders(workspace: Path, config: Path) -> list[Path]:
    """Lista as pastas de programas do espaço de trabalho original.

    Parameters
    ----------
    workspace : Path
        O espaço de trabalho original.
    config : Path
        O `config.yaml` da plataforma original.

    Returns
    -------
    list of Path
        As pastas que existem, a partir do espaço de trabalho, sem uma
        dentro de outra.
    """
    names = [TESTS_FOLDER, *_configured(config)]
    found = {_inside(workspace, name) for name in names}
    folders = sorted(
        folder
        for folder in found
        if folder is not None and (workspace / folder).is_dir()
    )
    return [
        folder
        for folder in folders
        if not any(folder != o and folder.is_relative_to(o) for o in folders)
    ]


def _files(folder: Path) -> Iterator[Path]:
    """Percorre os arquivos e os atalhos de uma pasta, sem segui-los."""
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or path.is_file():
            yield path
        elif path.name != "__pycache__":
            yield from _files(path)


def _same(source: Path, target: Path) -> bool:
    """Diz se os dois têm o mesmo conteúdo."""
    if source.is_symlink() or target.is_symlink():
        return (
            source.is_symlink()
            and target.is_symlink()
            and source.readlink() == target.readlink()
        )
    return target.is_file() and source.read_bytes() == target.read_bytes()


def _carry(source: Path, target: Path) -> Path | None:
    """Copia um arquivo; devolve a cópia ao lado quando há conflito."""
    taken = target.exists() or target.is_symlink()
    if taken and _same(source, target):
        return None
    beside = target.with_name(target.name + ORIGINAL_SUFFIX)
    destination = beside if taken else target
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination, follow_symlinks=False)
    return beside if taken else None


def carry_programs(old: Path, new: Path, folders: list[Path]) -> list[Pending]:
    """Copia os programas para o espaço de trabalho novo.

    Parameters
    ----------
    old : Path
        O espaço de trabalho original.
    new : Path
        O novo.
    folders : list of Path
        As pastas de `program_folders`.

    Returns
    -------
    list of Pending
        Uma pendência quando um arquivo do projeto novo difere do
        original; vazio no resto.
    """
    conflicts: list[str] = []
    for folder in folders:
        for source in _files(old / folder):
            relative = source.relative_to(old)
            if _carry(source, new / relative) is not None:
                conflicts.append(relative.as_posix())
    if not conflicts:
        return []
    return [
        Pending(
            "program_conflict",
            f"the new project already had another {', '.join(conflicts)}; "
            "it was kept, and yours is beside it as "
            f"<file>{ORIGINAL_SUFFIX}",
            severity="warning",
            options=(keep("keep the file of the new project"),),
        )
    ]
