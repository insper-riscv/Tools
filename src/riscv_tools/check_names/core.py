"""Acha os nomes recusados em textos e arquivos de um repositório."""

import fnmatch
from pathlib import Path
from typing import NamedTuple, cast

import yaml

from riscv_tools.check_names.rules import RULES
from riscv_tools.guides.files import git_files

# Pastas de terceiros e o que descreve execuções já feitas.
_ALWAYS_SKIPPED = ("*/vendor/*", "vendor/*", "*.lock")


class Finding(NamedTuple):
    """Um nome recusado num arquivo.

    Parameters
    ----------
    path : str
        O arquivo, relativo à raiz.
    line : int
        A linha, a partir de 1.
    found : str
        O texto recusado.
    replacement : str
        O que escrever no lugar.
    """

    path: str
    line: int
    found: str
    replacement: str

    def __str__(self) -> str:
        """Diz onde está o nome e o que o substitui."""
        return (
            f"{self.path}:{self.line}: {self.found.strip()!r}: "
            f"use {self.replacement}"
        )


def findings(text: str, path: str) -> list[Finding]:
    """Lista os nomes recusados de um texto.

    Parameters
    ----------
    text : str
        O conteúdo do arquivo.
    path : str
        O arquivo, cujo sufixo escolhe as regras.

    Returns
    -------
    list of Finding
        Em ordem de linha.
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
    """Interrompe a leitura de um arquivo com nome recusado.

    Parameters
    ----------
    path : pathlib.Path
        O arquivo de plataforma ou de configuração.

    Raises
    ------
    ValueError
        Com cada nome recusado e o que escrever no lugar.
    """
    if not path.is_file():
        return
    found = findings(path.read_text(encoding="utf-8"), str(path))
    if found:
        raise ValueError("; ".join(str(item) for item in found))


def _excluded(root: Path) -> list[str]:
    """Lê `tree.check_names.exclude` de `paths.yaml`."""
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
    """Lista os nomes recusados nos arquivos rastreados pelo git.

    Os submódulos são conferidos nos repositórios deles. `.github/`,
    código de terceiros, arquivos de lock e arquivos binários ficam de
    fora, assim como o que `tree.check_names.exclude` de `paths.yaml`
    nomear.

    Parameters
    ----------
    root : pathlib.Path
        A raiz do repositório.

    Returns
    -------
    list of Finding
        Em ordem de arquivo e linha.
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
