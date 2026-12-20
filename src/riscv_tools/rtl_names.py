"""Lê o que as entidades VHDL de um projeto declaram."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.sources.core import SourcesError, workspace

_NAMES = re.compile(r"^\s*(\w+(?:\s*,\s*\w+)*)\s*:", re.MULTILINE)


def _files_of(root: Path) -> list[str]:
    """Lista os arquivos VHDL dos manifestos de um workspace."""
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
    """Devolve o texto da cláusula generic de uma entidade.

    Parameters
    ----------
    text : str
        O fonte VHDL, já sem comentários.
    toplevel : str
        A entidade procurada.

    Returns
    -------
    str or None
        A cláusula (até o `port` ou o fim da entidade); None quando o
        fonte não contém a entidade.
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
    """Lê um arquivo VHDL sem comentários; vazio para o resto."""
    if path.suffix.lower() not in (".vhd", ".vhdl") or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return re.sub(r"--[^\n]*", "", text)


def _names_of(clause: str) -> set[str]:
    """Lista, em minúsculas, os nomes de uma cláusula generic."""
    return {
        name.strip().lower()
        for group in _NAMES.findall(clause)
        for name in group.split(",")
    }


def declared_generics(
    sources: Iterable[str], toplevel: str
) -> set[str] | None:
    """Lista, em minúsculas, os generics da entidade toplevel.

    Parameters
    ----------
    sources : iterable of str
        Os arquivos VHDL da simulação.
    toplevel : str
        A entidade toplevel.

    Returns
    -------
    set of str or None
        Os nomes dos generics; None quando nenhum arquivo declara a
        entidade, de modo que nada se presume sobre ela.
    """
    for source in sources:
        text = _vhdl_text(Path(source))
        clause = _generic_clause(text, toplevel) if text else None
        if clause is not None:
            return _names_of(clause)
    return None


@dataclass(frozen=True)
class RtlNames:
    """Os nomes que as entidades de um projeto declaram.

    Parameters
    ----------
    around : pathlib.Path or None, optional
        Uma pasta do projeto, como a do arquivo de plataforma; ela e as
        pastas acima são pesquisadas. None não lê nada, e todo nome fica
        como o Tools o escreve.
    """

    around: Path | None = None

    def generics(self, entity: str) -> set[str]:
        """Lista os generics de uma entidade do projeto.

        Parameters
        ----------
        entity : str
            A entidade.

        Returns
        -------
        set of str
            Os nomes em minúsculas; vazio quando nenhum manifesto em
            volta da pasta declara a entidade.
        """
        if self.around is None:
            return set()
        start = self.around.resolve()
        for folder in (start, *start.parents):
            declared = declared_generics(_files_of(folder), entity)
            if declared is not None:
                return declared
        return set()
