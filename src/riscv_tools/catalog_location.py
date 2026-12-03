"""Localiza a pasta `boards/` do catálogo de placas.

O catálogo fica em `boards/`, no repositório das plataformas, ou em
`Platform/boards/`, quando o espaço de trabalho monta a base comum
`Platform` como pasta. Este é o único módulo que sabe os dois lugares.
"""

from pathlib import Path

PLATFORM_FOLDER = "Platform"
BOARDS_FOLDER = "boards"
FAMILIES_FOLDER = "families"


def boards_folder(root: Path) -> Path:
    """Dá a pasta `boards/` de um espaço de trabalho.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.

    Returns
    -------
    Path
        `<raiz>/Platform/boards` quando a pasta existe, senão
        `<raiz>/boards`, exista ela ou não.
    """
    mounted = root / PLATFORM_FOLDER / BOARDS_FOLDER
    return mounted if mounted.is_dir() else root / BOARDS_FOLDER


def find_boards_folder(start: Path) -> Path | None:
    """Acha o catálogo de placas acima de um arquivo.

    Parameters
    ----------
    start : Path
        Um arquivo do espaço de trabalho, como um `platform.yaml`.

    Returns
    -------
    Path or None
        O catálogo mais próximo que tem a pasta `families`, subindo a
        partir do arquivo; `None` quando não há.
    """
    for folder in start.resolve().parents:
        boards = boards_folder(folder)
        if (boards / FAMILIES_FOLDER).is_dir():
            return boards
    return None
