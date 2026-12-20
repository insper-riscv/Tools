"""Encontra os componentes de que um topo de placa gerado precisa.

O topo é renderizado primeiro, e cada entidade e pacote que ele cita é
procurado nas fontes dos componentes do espaço de trabalho, então a
lista acompanha o gerador e nunca uma tabela fixa.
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
    """Lista as unidades que arquivos VHDL usam da biblioteca.

    Parameters
    ----------
    texts : iterable of str
        O conteúdo dos arquivos.

    Returns
    -------
    set of str
        Nomes em minúsculas.
    """
    return {name.lower() for text in texts for name in _USED.findall(text)}


def declared_units(texts: Iterable[str]) -> set[str]:
    """Lista as entidades e os pacotes que arquivos VHDL declaram.

    Parameters
    ----------
    texts : iterable of str
        O conteúdo dos arquivos.

    Returns
    -------
    set of str
        Nomes em minúsculas.
    """
    return {name.lower() for text in texts for name in _DECLARED.findall(text)}


def _component_units(folder: Path, sources: tuple[str, ...]) -> set[str]:
    """Lista as unidades que os arquivos de um componente declaram.

    Parameters
    ----------
    folder : Path
        Pasta do repositório do componente.
    sources : tuple of str
        Seus arquivos.

    Returns
    -------
    set of str
        Nomes em minúsculas; um arquivo ausente ou que não seja VHDL não
        declara nada.
    """
    return declared_units(
        (folder / path).read_text(encoding="utf-8", errors="replace")
        for path in sources
        if path.endswith(".vhd") and (folder / path).is_file()
    )


def providers(root: Path) -> Mapping[str, list[tuple[int, str]]]:
    """Indexa os componentes de um espaço de trabalho pelas unidades.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.

    Returns
    -------
    Mapping of str to list of (int, str)
        Para cada unidade, os componentes cujos próprios arquivos a
        declaram, como o número de arquivos do componente e
        `<repositório>/<componente>`.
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
    """Lista os componentes de que os arquivos renderizados precisam.

    Parameters
    ----------
    root : Path
        A raiz do espaço de trabalho.
    files : Mapping of str to str
        Os arquivos renderizados do projeto da placa, por nome.
    own : tuple of str
        Componentes listados primeiro, quaisquer que sejam os nomes
        citados nos arquivos (o SoC e os pacotes da plataforma).

    Returns
    -------
    tuple of str
        `own` e, para cada unidade que os arquivos usam e não declaram,
        o componente com menos arquivos que a contém.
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
