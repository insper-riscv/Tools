"""Lista os arquivos de um repositório que cada guia cobre."""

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
# A única pasta oculta com código da organização (scripts de CI).
_CI_FOLDER = ".github"
_THIRD_PARTY = frozenset(
    {"vendor", "node_modules", "build", "sim_build", "third_party"}
)


def classify(path: str) -> str | None:
    """Diz qual guia cobre um arquivo.

    Parameters
    ----------
    path : str
        O caminho relativo à raiz do repositório, na forma POSIX.

    Returns
    -------
    str or None
        A linguagem, ou None quando nenhum guia cobre o arquivo.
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
    """Lê a seção `guides` da `tree` do `paths.yaml`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    dict of str to object
        A seção; vazia quando o repositório não tem.
    """
    section = tree_config(root).get("guides")
    if not isinstance(section, dict):
        return {}
    return cast("dict[str, object]", section)


def extra_arguments(root: Path) -> dict[str, list[str]]:
    """Lê os argumentos que o `paths.yaml` acrescenta às ferramentas.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    dict of str to list of str
        Os argumentos extras de linha de comando de cada ferramenta.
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
    """Lê os globs que o `paths.yaml` tira de todos os guias.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        Os globs, de arquivos gerados e de cópias de outros projetos.
    """
    listed = _guides_section(root).get("exclude")
    if not isinstance(listed, list):
        return []
    return [str(glob) for glob in cast("list[object]", listed)]


class GitListingError(RuntimeError):
    """O git não conseguiu listar os arquivos do repositório."""


def git_files(root: Path) -> list[str]:
    """Lista os arquivos que o git rastreia num repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        Os caminhos rastreados, relativos à raiz.

    Raises
    ------
    GitListingError
        O git falhou, por exemplo quando recusa uma pasta que é de outro
        usuário (`safe.directory`), o que de outro modo pareceria um
        repositório sem nada a conferir.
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
    """Distingue um arquivo da organização de um de terceiros.

    Parameters
    ----------
    path : str
        O caminho relativo à raiz.
    skipped : tuple of str
        As pastas de submódulo.
    globs : list of str
        Os globs que o `paths.yaml` exclui.

    Returns
    -------
    bool
        Falso para submódulos, código de terceiros, saída de build e os
        arquivos que os globs nomeiam.
    """
    parts = path.split("/")
    hidden = parts[1:] if parts[0] == _CI_FOLDER else parts
    if any(part in _THIRD_PARTY or part.startswith(".") for part in hidden):
        return False
    if any(path.startswith(f"{folder}/") for folder in skipped):
        return False
    return not any(fnmatch.fnmatch(path, glob) for glob in globs)


def guide_files(root: Path) -> dict[str, list[str]]:
    """Agrupa os arquivos do repositório pelo guia que os cobre.

    Parameters
    ----------
    root : Path
        A raiz do repositório, com uma pasta `.git`.

    Returns
    -------
    dict of str to list of str
        Os arquivos de cada linguagem que tem pelo menos um, na ordem de
        `LANGUAGES`.
    """
    skipped = tuple(sorted(submodule_paths(root)))
    globs = excluded_globs(root)
    grouped: dict[str, list[str]] = {}
    for path in sorted(git_files(root)):
        language = classify(path)
        if language and _is_ours(path, skipped, globs):
            grouped.setdefault(language, []).append(path)
    return {name: grouped[name] for name in LANGUAGES if name in grouped}
