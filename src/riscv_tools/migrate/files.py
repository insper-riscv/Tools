"""Copia para o projeto novo o que é da pessoa.

O código das aplicações, os arquivos que ela pôs na pasta do projeto e
os que pôs na pasta da plataforma vão junto. O que o Tools gera não vai,
porque é gerado de novo. Nada do original é escrito.
"""

import re
import shutil
from collections.abc import Iterable
from pathlib import Path

from riscv_tools.migrate.pending import Pending, keep
from riscv_tools.new_project.readme import README_FILE

APP_FILE = "rv32.toml"
SOFTWARE = "software"
# Escritos de novo no projeto novo, ou que não passam de um projeto a
# outro.
_OWN = ("project.yaml", "rt", "logs", "build", ".git")
# O que a compilação de uma aplicação deixa na pasta dela.
_OUTPUTS = ("build", "target", "logs", ".rv32")
_GENERATED_README = re.compile(
    r"Projeto criado por `riscv-tools|Project created by `riscv-tools"
)
_CONFIG_LINE = re.compile(r"""^(config\s*=\s*)(["'])(.*?)\2""", re.MULTILINE)
_CABLE_LINE = re.compile(r"^jtag_hardware\s*=", re.MULTILINE)


def _ignored(folder: str, names: list[str]) -> list[str]:
    """Deixa fora o que a compilação de uma aplicação gerou."""
    if APP_FILE not in names:
        return []
    return [n for n in names if n in _OUTPUTS and (Path(folder) / n).is_dir()]


def _copy(source: Path, target: Path) -> None:
    """Copia um arquivo ou uma pasta, com os atalhos como atalhos."""
    if source.is_dir() and not source.is_symlink():
        shutil.copytree(
            source, target, symlinks=True, ignore=_ignored, dirs_exist_ok=True
        )
        return
    shutil.copy2(source, target, follow_symlinks=False)


def copy_project(source: Path, target: Path, workspace: str) -> bool:
    """Copia os arquivos da pasta do projeto.

    Parameters
    ----------
    source : Path
        O projeto original.
    target : Path
        O projeto novo.
    workspace : str
        A pasta do espaço de trabalho, que não é copiada.

    Returns
    -------
    bool
        Verdadeiro quando o `README.md` é o da pessoa, e fica.
    """
    for entry in sorted(source.iterdir()):
        if entry.name not in (*_OWN, workspace):
            _copy(entry, target / entry.name)
    readme = source / README_FILE
    if not readme.is_file():
        return False
    text = readme.read_text(encoding="utf-8", errors="replace")
    return _GENERATED_README.search(text) is None


def applications(project: Path) -> list[str]:
    """Lista as pastas com aplicação, a partir do projeto."""
    found = ["."] if (project / APP_FILE).is_file() else []
    folder = project / SOFTWARE
    if folder.is_dir():
        found += [
            f"{SOFTWARE}/{entry.name}"
            for entry in sorted(folder.iterdir())
            if (entry / APP_FILE).is_file()
        ]
    return found


def _retarget(
    app: Path, old: Path, new: Path, configs: tuple[Path, Path]
) -> bool:
    """Aponta o `config` de uma aplicação para a plataforma nova.

    Devolve falso quando o `config` escrito não é o da plataforma
    migrada, caso em que fica como está.
    """
    path = app / APP_FILE
    text = path.read_text(encoding="utf-8")
    found = _CONFIG_LINE.search(text)
    if found is None:
        return True
    original = old / app.relative_to(new)
    if (original / found[3]).resolve() != (old / configs[0]).resolve():
        return False
    # O mesmo número de níveis até a pasta do projeto.
    up = "../" * len(app.relative_to(new).parts)
    line = f"{found[1]}{found[2]}{up}{configs[1].as_posix()}{found[2]}"
    path.write_text(
        text[: found.start()] + line + text[found.end() :], encoding="utf-8"
    )
    return True


def _app_note(code: str, app: str, message: str, severity: str) -> Pending:
    """Escreve uma pendência de uma aplicação."""
    return Pending(
        code,
        f"{app}/{APP_FILE}: {message}",
        severity=severity,
        options=(keep("seen"),),
        subject=app,
    )


def adapt_applications(
    source: Path, target: Path, configs: tuple[Path, Path]
) -> list[Pending]:
    """Acerta o `rv32.toml` de cada aplicação copiada.

    Parameters
    ----------
    source : Path
        O projeto original.
    target : Path
        O projeto novo.
    configs : tuple of (Path, Path)
        O `config.yaml` antigo e o novo, a partir do projeto.

    Returns
    -------
    list of Pending
        O que a pessoa precisa conferir.
    """
    found: list[Pending] = []
    apps = applications(target)
    for app in apps:
        folder = target / app
        if not _retarget(folder, source, target, configs):
            found.append(
                _app_note(
                    "app_config",
                    app,
                    "project.config points to a platform that was not "
                    "migrated",
                    "warning",
                )
            )
        if _CABLE_LINE.search((folder / APP_FILE).read_text("utf-8")):
            found.append(
                _app_note(
                    "app_cable",
                    app,
                    "jtag_hardware names a cable of the old board",
                    "warning",
                )
            )
    if apps:
        found.append(
            Pending(
                "app_drivers",
                f"regenerate the drivers of the applications "
                f"({', '.join(apps)}) and review the code that uses what "
                "changed",
                severity="note",
                options=(keep("seen"),),
            )
        )
    return found


def copy_platform(
    source: Path, target: Path, skip: Iterable[Path]
) -> list[str]:
    """Copia o que a pessoa pôs na pasta da plataforma.

    Parameters
    ----------
    source : Path
        A pasta da plataforma original.
    target : Path
        A pasta da plataforma nova.
    skip : iterable of Path
        Os arquivos que o Tools escreve, a partir da pasta.

    Returns
    -------
    list of str
        Os arquivos copiados.
    """
    generated = {path.as_posix() for path in skip}
    found: list[str] = []
    for path in sorted(source.rglob("*")):
        name = path.relative_to(source).as_posix()
        if path.is_dir() or name in generated:
            continue
        if path.name.startswith(".candidate-"):
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination, follow_symlinks=False)
        found.append(name)
    return found
