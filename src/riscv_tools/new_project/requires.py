"""Find the components a generated board top needs.

The top is rendered first, and every entity and package it names is
looked up in the sources of the components of the workspace, so the
list follows the generator and never a fixed table.
"""

import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from riscv_tools.sources import workspace

_USED = re.compile(r"\b(?:entity|use)\s+work\.(\w+)", re.IGNORECASE)
_DECLARED = re.compile(
    r"^\s*(?:entity|package)\s+(?!body\b)(\w+)\s+is\b",
    re.IGNORECASE | re.MULTILINE,
)


def used_units(texts: Iterable[str]) -> set[str]:
    """List the units a set of VHDL files takes from the library.

    Parameters
    ----------
    texts : iterable of str
        The contents of the files.

    Returns
    -------
    set of str
        Names in lower case.
    """
    return {name.lower() for text in texts for name in _USED.findall(text)}


def declared_units(texts: Iterable[str]) -> set[str]:
    """List the entities and packages a set of VHDL files declares.

    Parameters
    ----------
    texts : iterable of str
        The contents of the files.

    Returns
    -------
    set of str
        Names in lower case.
    """
    return {name.lower() for text in texts for name in _DECLARED.findall(text)}


def _component_units(folder: Path, sources: tuple[str, ...]) -> set[str]:
    """List the units the files of a component declare.

    Parameters
    ----------
    folder : Path
        Folder of the repository of the component.
    sources : tuple of str
        Its files.

    Returns
    -------
    set of str
        Names in lower case; a file that is missing or is not VHDL
        declares nothing.
    """
    return declared_units(
        (folder / path).read_text(encoding="utf-8", errors="replace")
        for path in sources
        if path.endswith(".vhd") and (folder / path).is_file()
    )


def providers(root: Path) -> Mapping[str, list[tuple[int, str]]]:
    """Index the components of a workspace by the units they hold.

    Parameters
    ----------
    root : Path
        The workspace root.

    Returns
    -------
    Mapping of str to list of (int, str)
        For each unit, the components whose own files declare it, as
        the number of files of the component and
        `<repository>/<component>`.
    """
    found: dict[str, list[tuple[int, str]]] = {}
    for repository, (folder, provides) in workspace(root).items():
        for name, component in provides.components.items():
            entry = (len(component.sources), f"{repository}/{name}")
            for unit in _component_units(folder, component.sources):
                found.setdefault(unit, []).append(entry)
    return found


def top_requires(
    root: Path, files: Mapping[str, str], own: tuple[str, ...]
) -> tuple[str, ...]:
    """List the components the rendered files of a board need.

    Parameters
    ----------
    root : Path
        The workspace root.
    files : Mapping of str to str
        The rendered files of the board project, by name.
    own : tuple of str
        Components listed first whatever the files name (the SoC and
        the packages of the platform).

    Returns
    -------
    tuple of str
        `own` and, for each unit the files use and do not declare, the
        component with the fewest files that holds it.
    """
    vhdl = [text for name, text in files.items() if name.endswith(".vhd")]
    wanted = used_units(vhdl) - declared_units(vhdl)
    index = providers(root)
    found = list(own)
    # Um componente já listado em `own`, com ou sem o nome do
    # repositório, não entra outra vez.
    listed = {name.rpartition("/")[2] for name in own}
    for unit in sorted(wanted):
        options = index.get(unit)
        if not options:
            continue
        best = min(options)[1]
        if best not in found and best.rpartition("/")[2] not in listed:
            found.append(best)
    return tuple(found)
