"""Gera e verifica os documentos IP-XACT de um repositório."""

import difflib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.ipxact import manifest
from riscv_tools.ipxact.component import Source, build, serialize
from riscv_tools.ipxact.extract import Extraction, extract
from riscv_tools.ipxact.model import ExtractError
from riscv_tools.ipxact.schema import schema_errors
from riscv_tools.ipxact.semantic import check_component
from riscv_tools.ipxact.vlnv import (
    VENDOR,
    Vlnv,
    library_of,
    repository_version,
)
from riscv_tools.sources.core import workspace

OUTPUT = "ipxact"
SUFFIX = ".component.xml"


@dataclass(frozen=True)
class Plan:
    """Os documentos que um repositório deveria ter.

    Parameters
    ----------
    documents : dict of str to str
        O texto de cada documento, pelo nome do arquivo.
    problems : list of str
        O que impede a geração de um documento.
    """

    documents: dict[str, str]
    problems: list[str]


def _exception_problems(
    extraction: Extraction, skipped: dict[str, str], components: set[str]
) -> list[str]:
    """Lista as exceções desnecessárias ou que não correspondem a nada.

    Parameters
    ----------
    extraction : Extraction
        O que foi lido do VHDL.
    skipped : dict of str to str
        As exceções do `paths.yaml`.
    components : set of str
        Os componentes do manifesto.

    Returns
    -------
    list of str
        As exceções sobre entidade ou componente que se traduz, as que
        não citam nada e cada falha que nenhuma exceção cobre.
    """
    entities = {item.entity.name for item in extraction.found}
    needless = _translated(extraction)
    problems: list[str] = []
    for name in sorted(skipped):
        if name in entities:
            problems.append(
                f"exception {name}: the entity translates, remove it"
            )
        elif name in needless:
            problems.append(
                f"exception {name}: every entity of the component"
                " translates, remove it"
            )
        elif name not in extraction.failures and name not in components:
            problems.append(f"exception {name}: names no entity or component")
    problems.extend(
        f"{name}: {reason}"
        for name, reason in extraction.failures.items()
        if name not in skipped
    )
    return problems


def _translated(extraction: Extraction) -> set[str]:
    """Lista os componentes que não precisam de exceção.

    Toda entidade de um componente desses se traduz, e nenhuma é também
    a entidade de outro componente (um modelo de simulação ao lado do
    bloco real, caso em que deixar um de fora é o motivo da exceção).
    """
    names = Counter(item.entity.name for item in extraction.found)
    repeated = {
        item.component
        for item in extraction.found
        if names[item.entity.name] > 1
    }
    return {item.component for item in extraction.found} - (
        repeated | extraction.failed
    )


def plan(root: Path) -> Plan:
    """Calcula os documentos de um repositório a partir do seu VHDL.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    Plan
        Os documentos e os problemas que impedem outros.
    """
    root = root.resolve()
    extraction = extract(root)
    skipped, problems = manifest.exceptions(root)
    repositories = workspace(root)
    own = next(iter(repositories))
    provides = repositories[own][1]
    version = repository_version(root)
    documents: dict[str, str] = {}
    for item in extraction.found:
        entity = item.entity
        if entity.name in skipped or item.component in skipped:
            continue
        vlnv = Vlnv(VENDOR, library_of(own), entity.name, version)
        name = vlnv.file_name("component")
        if name in documents:
            problems.append(f"{entity.name}: declared by two components")
            continue
        requires = provides.components[item.component].requires
        source = Source(vlnv, item.component, item.sources, requires)
        documents[name] = serialize(build(entity, source))
    problems.extend(
        _exception_problems(extraction, skipped, set(provides.components))
    )
    return Plan(documents, problems)


def _stored(root: Path) -> dict[str, str]:
    """Lê os documentos de componente que o repositório tem."""
    folder = root / OUTPUT
    if not folder.is_dir():
        return {}
    return {
        path.name: path.read_text()
        for path in sorted(folder.glob(f"*{SUFFIX}"))
    }


def differences(root: Path, documents: dict[str, str]) -> list[str]:
    """Compara os documentos armazenados com os gerados.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    documents : dict of str to str
        Os documentos gerados.

    Returns
    -------
    list of str
        Uma linha por documento ausente, obsoleto ou diferente.
    """
    stored = _stored(root)
    found = [
        f"{OUTPUT}/{name}: missing, run `riscv-tools ipxact generate`"
        for name in sorted(documents.keys() - stored.keys())
    ]
    found.extend(
        f"{OUTPUT}/{name}: stale, not generated from any entity"
        for name in sorted(stored.keys() - documents.keys())
    )
    for name in sorted(documents.keys() & stored.keys()):
        if documents[name] != stored[name]:
            delta = difflib.unified_diff(
                stored[name].splitlines(),
                documents[name].splitlines(),
                lineterm="",
                n=0,
            )
            first = next((x for x in list(delta)[2:] if x[0] in "+-"), "")
            found.append(f"{OUTPUT}/{name}: differs from the VHDL ({first})")
    return found


def write(root: Path, documents: dict[str, str]) -> list[str]:
    """Grava os documentos e remove os obsoletos.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    documents : dict of str to str
        Os documentos gerados.

    Returns
    -------
    list of str
        Os nomes gravados.
    """
    folder = root / OUTPUT
    folder.mkdir(exist_ok=True)
    for name in sorted(_stored(root).keys() - documents.keys()):
        (folder / name).unlink()
    for name, text in documents.items():
        (folder / name).write_text(text)
    return sorted(documents)


def validate(root: Path) -> list[str]:
    """Valida os documentos armazenados contra a norma.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        As violações do esquema e as regras semânticas violadas.
    """
    found: list[str] = []
    for path in sorted((root / OUTPUT).glob(f"*{SUFFIX}")):
        errors = schema_errors(path)
        found.extend(errors)
        if not errors:
            found.extend(check_component(path))
    return found


def check(root: Path) -> list[str]:
    """Roda todas as verificações do repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        Os problemas, ou seja, o que não pode ser gerado, o que difere
        dos documentos armazenados e o que a norma rejeita neles.
    """
    try:
        planned = plan(root)
    except ExtractError as error:
        return [str(error)]
    return [
        *planned.problems,
        *differences(root, planned.documents),
        *validate(root),
    ]
