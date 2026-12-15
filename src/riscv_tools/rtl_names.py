"""Read what the VHDL entities of a project declare."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.sources.core import SourcesError, workspace

_NAMES = re.compile(r"^\s*(\w+(?:\s*,\s*\w+)*)\s*:", re.MULTILINE)


def _files_of(root: Path) -> list[str]:
    """List the VHDL files the manifests of a workspace declare."""
    try:
        repositories = workspace(root)
    except SourcesError:
        return []
    return [
        str(folder / file)
        for folder, provides in repositories.values()
        for component in provides.components.values()
        for file in component.sources
    ]


def _generic_clause(text: str, toplevel: str) -> str | None:
    """Return the text of the generic clause of an entity.

    Parameters
    ----------
    text : str
        The VHDL source, comments already removed.
    toplevel : str
        The entity to look for.

    Returns
    -------
    str or None
        The clause (up to its `port` or the end of the entity); None
        when the source does not hold the entity.
    """
    start = re.search(rf"\bentity\s+{re.escape(toplevel)}\s+is\b", text, re.I)
    if start is None:
        return None
    body = text[start.end() :]
    end = re.search(r"^\s*end\b", body, re.I | re.MULTILINE)
    body = body[: end.start()] if end else body
    port = re.search(r"^\s*port\s*\(", body, re.I | re.MULTILINE)
    return body[: port.start()] if port else body


def _vhdl_text(path: Path) -> str:
    """Read a VHDL file without comments; empty for anything else."""
    if path.suffix.lower() not in (".vhd", ".vhdl") or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return re.sub(r"--[^\n]*", "", text)


def _names_of(clause: str) -> set[str]:
    """List the names a generic clause declares, in lowercase."""
    return {
        name.strip().lower()
        for group in _NAMES.findall(clause)
        for name in group.split(",")
    }


def declared_generics(
    sources: Iterable[str], toplevel: str
) -> set[str] | None:
    """List the generics of the toplevel entity, in lowercase.

    Parameters
    ----------
    sources : iterable of str
        The VHDL files of the simulation.
    toplevel : str
        The toplevel entity.

    Returns
    -------
    set of str or None
        The generic names; None when no file declares the entity, so
        nothing is assumed about it.
    """
    for source in sources:
        text = _vhdl_text(Path(source))
        clause = _generic_clause(text, toplevel) if text else None
        if clause is not None:
            return _names_of(clause)
    return None


@dataclass(frozen=True)
class RtlNames:
    """The names that the entities of a project declare.

    Parameters
    ----------
    around : pathlib.Path or None, optional
        A folder of the project, such as the one of the platform file;
        it and its parents are searched. None reads nothing, and every
        name stays as the Tools write it.
    """

    around: Path | None = None

    def generics(self, entity: str) -> set[str]:
        """List the generics of an entity of the project.

        Parameters
        ----------
        entity : str
            The entity.

        Returns
        -------
        set of str
            The names in lower case; empty when no manifest around the
            folder declares the entity.
        """
        if self.around is None:
            return set()
        start = self.around.resolve()
        for folder in (start, *start.parents):
            declared = declared_generics(_files_of(folder), entity)
            if declared is not None:
                return declared
        return set()
