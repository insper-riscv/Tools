"""Lista os arquivos VHDL que o guia de estilo cobre.

A lista são os arquivos que o projeto escreve à mão: `src/**/*.vhd` e
`tests/vhdl/*.vhd`, sem código de terceiros (`vendor/`), sem submódulos
(`src/common`) e sem os arquivos que o `paths.yaml` cita em
`tree.vhdl_style.exclude`. Os top-levels da placa, na pasta de uma
família de dispositivos (`cyclone-v/`, `cyclone-iv-e/`, `max-10/`, ...),
estão na lista, mas à parte, porque os nomes deles vêm do `.qsf` do
Quartus.
"""

import fnmatch
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from riscv_tools.repo_walk import list_files, tree_config

#: As famílias do catálogo (`boards/families/` do Platform). O
#: `new-project` escreve a plataforma em `src/<família>/<nome>/`.
BOARD_FOLDERS = frozenset(
    {"cyclone-10-lp", "cyclone-iv-e", "cyclone-v", "cyclone-v-soc", "max-10"}
)
_TEST_PATH_PARTS = 3
_IP_MARKERS = ("megafunction wizard", "altera_mf")


def _extra_excludes(root: Path) -> list[str]:
    """Lê os globs que o `paths.yaml` acrescenta às exclusões.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        Os globs, vazio quando o repositório não cita nenhum.
    """
    section = tree_config(root).get("vhdl_style")
    if not isinstance(section, dict):
        return []
    listed = cast("dict[str, object]", section).get("exclude", [])
    if not isinstance(listed, list):
        return []
    return [str(glob) for glob in cast("list[object]", listed)]


def is_generated_ip(relative: str, text: str) -> bool:
    """Distingue um IP do Quartus de um arquivo escrito à mão.

    Parameters
    ----------
    relative : str
        O caminho relativo à raiz do repositório, em formato POSIX.
    text : str
        O conteúdo do arquivo.

    Returns
    -------
    bool
        True quando o arquivo está na pasta de uma família de
        dispositivos ou instancia uma megafunção do Quartus
        (`altera_mf`).
    """
    return is_board_file(relative) or has_ip_marker(text)


def has_ip_marker(text: str) -> bool:
    """Diz se um arquivo se declara uma megafunção do Quartus.

    Parameters
    ----------
    text : str
        O conteúdo do arquivo.

    Returns
    -------
    bool
        True quando o texto cita `altera_mf` ou o assistente.
    """
    lowered = text.lower()
    return any(marker in lowered for marker in _IP_MARKERS)


def is_board_file(relative: str) -> bool:
    """Distingue um top-level da placa do resto das fontes.

    Parameters
    ----------
    relative : str
        O caminho relativo à raiz do repositório, em formato POSIX.

    Returns
    -------
    bool
        True quando uma pasta do caminho é uma família de dispositivos,
        em maiúsculas ou minúsculas.
    """
    folders = relative.split("/")[:-1]
    return not BOARD_FOLDERS.isdisjoint(part.lower() for part in folders)


def _in_scope(relative: str) -> bool:
    """Diz se um caminho é um dos que o guia de estilo cobre.

    Parameters
    ----------
    relative : str
        O caminho relativo à raiz do repositório, em formato POSIX.

    Returns
    -------
    bool
        True para `src/**/*.vhd` e `tests/vhdl/*.vhd`.
    """
    parts = relative.split("/")
    return parts[0] == "src" or (
        len(parts) == _TEST_PATH_PARTS and parts[:2] == ["tests", "vhdl"]
    )


def select_files(
    root: Path, candidates: Sequence[str], board: bool
) -> list[str]:
    """Escolhe, entre os arquivos dados, os de uma execução do VSG.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    candidates : Sequence of str
        Os arquivos, relativos à raiz, em formato POSIX.
    board : bool
        True para os top-levels da placa, False para os demais.

    Returns
    -------
    list of str
        Os candidatos desse grupo que `tree.vhdl_style.exclude` não
        cita.
    """
    excludes = _extra_excludes(root)
    return [
        relative
        for relative in candidates
        if is_board_file(relative) == board
        and not any(fnmatch.fnmatch(relative, glob) for glob in excludes)
    ]


def vhdl_files(root: Path, board: bool = False) -> list[str]:
    """Lista os arquivos VHDL que o guia de estilo cobre.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    board : bool, optional
        True para os top-levels da placa (na pasta de uma família de
        dispositivos), False para todos os outros arquivos; por padrão
        False.

    Returns
    -------
    list of str
        Os caminhos relativos à raiz, em formato POSIX e em ordem.
    """
    paths = (p.relative_to(root).as_posix() for p in list_files(root, ".vhd"))
    return select_files(root, [p for p in paths if _in_scope(p)], board)
