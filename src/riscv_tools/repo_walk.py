"""Percorre os arquivos de um repositório que pertencem a ele.

As checagens que leem um repositório inteiro (`tree_check`,
`vhdl_style`) compartilham esta varredura, por isso concordam sobre o
que faz parte do repositório: ela deixa de fora pastas ocultas, saídas
de build, código de terceiros em `vendor` e qualquer pasta que seja um
repositório próprio (um submódulo), cujos arquivos são checados no
repositório dele. Um submódulo é reconhecido pelo caminho em
`.gitmodules` (assim um clone sem `.git`, como uma cópia feita por
rsync, ainda o deixa de fora) e por uma entrada `.git` na pasta.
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
    """Lê a seção `tree` do `paths.yaml` do repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    dict of str to Any
        A seção, ou um mapeamento vazio quando o arquivo ou a seção não
        existe.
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
    """Lê as seções do `.gitmodules` de uma raiz.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of dict of {str: str}
        As chaves de cada seção; vazia quando não há `.gitmodules` ou
        ele não pode ser lido.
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
    """Normaliza o `path` de uma seção do `.gitmodules`."""
    return Path(section["path"]).as_posix().strip("/")


def submodule_paths(root: Path) -> frozenset[str]:
    """Lê os caminhos de submódulos do `.gitmodules` de uma raiz.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    frozenset of str
        Os caminhos, relativos à raiz e com separadores `/`; vazio
        quando não há `.gitmodules` ou ele não pode ser lido.
    """
    return frozenset(
        _module_path(section)
        for section in _submodule_sections(root)
        if "path" in section
    )


def submodule_urls(root: Path) -> dict[str, str]:
    """Lê o endereço de cada submódulo de uma raiz.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    dict of {str: str}
        O endereço por caminho de submódulo; uma seção sem `path` ou sem
        `url` fica de fora.
    """
    return {
        _module_path(section): section["url"]
        for section in _submodule_sections(root)
        if "path" in section and "url" in section
    }


def directories(root: Path, under: str = ".") -> Iterator[Path]:
    """Percorre as pastas do repositório que pertencem a ele.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    under : str, optional
        A pasta, relativa à raiz, onde a varredura começa; por padrão, a
        própria raiz. Os submódulos são sempre comparados com a raiz.

    Yields
    ------
    Path
        Cada pasta abaixo da pasta inicial.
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
    """Lista os arquivos com um sufixo nas pastas do repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    suffix : str
        O final do nome do arquivo, como `.vhd`.
    under : str, optional
        A pasta, relativa à raiz, onde a listagem começa; por padrão, a
        própria raiz.

    Yields
    ------
    Path
        Cada arquivo encontrado, incluindo os da pasta inicial.
    """
    start = root / under
    if not start.is_dir():
        return
    for folder in (start, *directories(root, under)):
        for entry in sorted(folder.iterdir()):
            if entry.is_file() and entry.name.endswith(suffix):
                yield entry


def nested_submodule_paths(root: Path) -> frozenset[str]:
    """Lê os caminhos de submódulos de uma raiz e das que estão abaixo.

    Um projeto cujo único submódulo é o `Platform` chega aos módulos
    pelo `.gitmodules` do `Platform`, como `Platform/Core`; um projeto
    que lista ele mesmo os módulos os tem em `Core`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    frozenset of str
        Os caminhos, relativos à raiz e com separadores `/`, em
        qualquer profundidade, dos submódulos que um `.gitmodules`
        lista; vazio quando não há nenhum.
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
    """Acha a pasta de um módulo em um projeto.

    Parameters
    ----------
    root : Path
        A raiz do projeto.
    name : str
        O módulo, como `Core` ou `Memory`.

    Returns
    -------
    Path
        `<root>/<name>` quando existe, senão `<root>/Platform/<name>`
        quando essa existe, senão `<root>/<name>`.
    """
    direct = root / name
    nested = root / "Platform" / name
    return nested if not direct.is_dir() and nested.is_dir() else direct
