"""Which spelling of each switch the RTL of the workspace declares.

A file the Tools write has to compile with the RTL it sits next to,
before and after that RTL takes the new names (`riscv_tools.names`).

- A generated constant can have two names, so a generated package or
  header declares the current one and, when the default `config_pkg` of
  the Common-Components of the workspace already declares the new ones,
  the new one as an alias. With an older Common-Components no new name
  is written.
- A generic of an entity has one name, so the name written is the one
  the entity declares.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from riscv_tools import memory_names, names
from riscv_tools.sources.core import SourcesError, workspace

# Onde o pacote padrão fica: em quem monta o Common-Components como
# submódulo, em `src/common` e no próprio Common-Components.
_DEFAULT_PLACES = (
    "Common-Components/src/config_pkg.vhd",
    "src/common/src/config_pkg.vhd",
    "src/config_pkg.vhd",
)
_GENERATED = "Gerado por `riscv-tools`"
_NEW_NAMES = re.compile(
    r"^\s*(?:constant\s+ISA_M\s*:|alias\s+ISA_M\s)", re.I | re.M
)
_MEMORY_NAME = r"^\s*(?:constant|alias)\s+{}\b"
_DECLARED = re.compile(r"^[ \t]*constant[ \t]+(\w+)[ \t]*:[ \t]*(\w+)", re.M)
_NAMES = re.compile(r"^\s*(\w+(?:\s*,\s*\w+)*)\s*:", re.MULTILINE)


def _default_packages(folder: Path) -> list[str]:
    """Read the default `config_pkg` files right below a folder."""
    texts = (
        path.read_text(encoding="utf-8", errors="replace")
        for path in (folder / place for place in _DEFAULT_PLACES)
        if path.is_file()
    )
    return [text for text in texts if _GENERATED not in text]


def declares_new_names(*anchors: Path) -> bool:
    """Tell whether the RTL around a file declares the new names.

    Parameters
    ----------
    *anchors : pathlib.Path
        Where to look from, such as the platform file and the project
        root: each one and then its parents, up to the first folder that
        holds a default `config_pkg`.

    Returns
    -------
    bool
        True when that package declares `ISA_M`; False when it does not
        or there is no default package to read.
    """
    for anchor in anchors:
        start = anchor.resolve()
        for folder in (start, *start.parents):
            found = _default_packages(folder)
            if found:
                return any(_NEW_NAMES.search(text) for text in found)
    return False


def _nearest_packages(anchors: tuple[Path, ...]) -> list[str]:
    """Read the first default `config_pkg` around the anchors."""
    for anchor in anchors:
        start = anchor.resolve()
        for folder in (start, *start.parents):
            found = _default_packages(folder)
            if found:
                return found
    return []


def memory_state(*anchors: Path) -> str:
    """Tell how the RTL around a file names its two memories.

    Parameters
    ----------
    *anchors : pathlib.Path
        Where to look from, as in `declares_new_names`.

    Returns
    -------
    str
        `memory_names.BOTH` when the default `config_pkg` declares
        `INSTR_BASE` and `FLASH_BASE`, `memory_names.NEW` when only the
        first, else `memory_names.OLD`.
    """
    found = _nearest_packages(anchors)
    new, old = (
        any(
            re.search(_MEMORY_NAME.format(name), text, re.I | re.M)
            for text in found
        )
        for name in ("INSTR_BASE", "FLASH_BASE")
    )
    if not new:
        return memory_names.OLD
    return memory_names.BOTH if old else memory_names.NEW


def alias_lines(package: str) -> str:
    """Declare the new name of each constant a package declares.

    Parameters
    ----------
    package : str
        The text of a generated package.

    Returns
    -------
    str
        One constant for each current name the package declares that has
        a new one, each with its comment and worth the current one;
        empty when there is none.
    """
    return "".join(
        f"\n    -- Nome novo de {old}.\n"
        f"    constant {names.CONSTANTS[old]:<18} : {kind} := {old};"
        for old, kind in _DECLARED.findall(package)
        if old in names.CONSTANTS
    )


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


def _port_clause(text: str, toplevel: str) -> str:
    """Return the text of an entity from its `port` to its `end`."""
    start = re.search(rf"\bentity\s+{re.escape(toplevel)}\s+is\b", text, re.I)
    if start is None:
        return ""
    body = text[start.end() :]
    end = re.search(r"^\s*end\b", body, re.I | re.MULTILINE)
    body = body[: end.start()] if end else body
    port = re.search(r"^\s*port\s*\(", body, re.I | re.MULTILINE)
    return body[port.end() :] if port else ""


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

    def ports(self, entity: str) -> set[str]:
        """List the ports of an entity of the project.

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
            for source in _files_of(folder):
                text = _vhdl_text(Path(source))
                clause = _port_clause(text, entity) if text else ""
                if clause:
                    return _names_of(clause)
        return set()

    def spelled(self, text: str) -> str:
        """Write a VHDL file with the memory names of the project.

        Parameters
        ----------
        text : str
            The file, with the inner names.

        Returns
        -------
        str
            The file in the spelling of `memory_state` of the folder.
        """
        if self.around is None:
            return text
        state = memory_state(self.around)
        # Com os dois nomes declarados, o topo segue lendo o anterior.
        if state != memory_names.NEW:
            return text
        return memory_names.spelled_as(text, state, ".vhd")

    def port_maps(self, entity: str, written: list[str]) -> list[str]:
        """Write each port of an instance with the declared name.

        Parameters
        ----------
        entity : str
            The entity the instance is of.
        written : list of str
            The associations `port => signal`, with the inner names.

        Returns
        -------
        list of str
            The same associations; a port of a direct memory takes its
            current name when the entity declares it.
        """
        declared = self.ports(entity)
        found: list[str] = []
        for line in written:
            name, arrow, value = line.partition(" => ")
            new = memory_names.port(name)
            found.append(f"{new}{arrow}{value}" if new in declared else line)
        return found

    def associations(self, entity: str, written: list[str]) -> list[str]:
        """Write each generic of an instance with the declared name.

        Parameters
        ----------
        entity : str
            The entity the instance is of.
        written : list of str
            The associations `name => value`, with the current names.

        Returns
        -------
        list of str
            The same associations; a name takes its new spelling when
            the entity declares it.
        """
        declared = self.generics(entity)
        found: list[str] = []
        for line in written:
            name, arrow, value = line.partition(" => ")
            new = (names.GENERICS | memory_names.GENERICS).get(name)
            found.append(f"{new}{arrow}{value}" if new in declared else line)
        return found
