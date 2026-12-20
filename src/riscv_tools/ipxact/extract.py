"""Extrai as entidades de um repositório a partir do seu VHDL.

Os arquivos são analisados na ordem que os manifestos `provides` dão, os
do repositório e os dos repositórios montados abaixo dele, e então a
árvore sintática de cada componente é lida para obter as entidades.
"""

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from riscv_tools.ipxact import ghdl_ast, stub
from riscv_tools.ipxact.model import Entity, ExtractError
from riscv_tools.sources import ordered_sources
from riscv_tools.sources.core import workspace


@dataclass(frozen=True)
class Found:
    """Uma entidade e o componente do manifesto que lista seu arquivo.

    Parameters
    ----------
    entity : Entity
        A entidade lida do VHDL.
    component : str
        O nome do componente em `provides`.
    sources : tuple of str
        Os arquivos desse componente, relativos à raiz do repositório.
    """

    entity: Entity
    component: str
    sources: tuple[str, ...]


def _prepare(root: Path, paths: list[str], scratch: Path) -> dict[Path, Path]:
    """Escolhe o arquivo a analisar para cada fonte.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    paths : list of str
        Os fontes, com as dependências primeiro, relativos à raiz.
    scratch : Path
        Onde os arquivos reduzidos são gravados.

    Returns
    -------
    dict of Path to Path
        O caminho analisado de cada fonte, em ordem, para o original.
    """
    chosen: dict[Path, Path] = {}
    for position, name in enumerate(paths):
        original = (root / name).resolve()
        if stub.needs_vendor_library(original.read_text()):
            reduced = scratch / "stubs" / str(position) / original.name
            stub.write_stub(original, reduced)
            chosen[reduced] = original
        else:
            chosen[original] = original
    return chosen


def _component(
    root: Path, own: str, name: str, sources: tuple[str, ...]
) -> tuple[list[Found], dict[str, str]]:
    """Lê as entidades de um componente, analisando o fecho dele.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    own : str
        O nome do repositório.
    name : str
        O nome do componente.
    sources : tuple of str
        Os arquivos do componente.

    Returns
    -------
    tuple of (list of Found, dict of str to str)
        As entidades do componente e, para cada uma que não pôde ser
        convertida, o motivo.
    """
    order = ordered_sources(root, [f"{own}/{name}"])
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        chosen = _prepare(root, order, work)
        ghdl_ast.analyze(list(chosen), work)
        by_original = {original: path for path, original in chosen.items()}
        wanted = {
            by_original[(root / path).resolve()]: (root / path).resolve()
            for path in sources
        }
        tree = ghdl_ast.dump(list(chosen), work)
        read = ghdl_ast.entities(tree, root, wanted)
        return [Found(entity, name, sources) for entity in read.entities], (
            read.failures
        )


class Extraction(NamedTuple):
    """O resultado da leitura de um repositório.

    Parameters
    ----------
    found : list of Found
        As entidades lidas.
    failures : dict of str to str
        Para cada entidade, ou componente quando o GHDL o rejeita, que
        não pôde ser lido, o motivo.
    failed : frozenset of str
        Os componentes com falha.
    """

    found: list[Found]
    failures: dict[str, str]
    failed: frozenset[str]


def extract(root: Path) -> Extraction:
    """Lê todas as entidades que o manifesto de um repositório lista.

    Cada componente é analisado com o próprio fecho em uma biblioteca
    própria, porque um repositório pode listar dois componentes que
    declaram a mesma entidade (um modelo de simulação ao lado do bloco
    real).

    Parameters
    ----------
    root : Path
        A raiz do repositório (um workspace cujo primeiro manifesto é o
        do próprio repositório).

    Returns
    -------
    Extraction
        As entidades com os componentes, na ordem do manifesto, e os
        componentes que falharam.

    Raises
    ------
    ExtractError
        Se o repositório não tem manifesto.
    """
    root = root.resolve()
    repositories = workspace(root)
    if not repositories:
        raise ExtractError(f"no provides manifest under {root}")
    own, (_, provides) = next(iter(repositories.items()))
    found: list[Found] = []
    failures: dict[str, str] = {}
    failed: set[str] = set()
    for name, component in provides.components.items():
        try:
            read, bad = _component(root, own, name, component.sources)
        except ExtractError as error:
            failures[name] = str(error)
            failed.add(name)
            continue
        found.extend(read)
        failures.update(bad)
        if bad:
            failed.add(name)
    return Extraction(found, failures, frozenset(failed))
