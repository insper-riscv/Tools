"""Ordena fontes VHDL numa ordem de dependência que o GHDL analisa.

O GHDL só analisa uma unidade de projeto depois das entidades que ela
instancia e dos pacotes que usa, então a ordem importa. Ela é deduzida
do próprio conteúdo dos arquivos, por uma análise leve com regex, sem
chamar o GHDL.
"""

import re
from collections.abc import Iterator
from pathlib import Path

ENTITY_DECL_RE = re.compile(r"\bentity\s+(\w+)\s+is\b", re.IGNORECASE)
PACKAGE_DECL_RE = re.compile(r"\bpackage\s+(\w+)\s+is\b", re.IGNORECASE)
ENTITY_DEP_RE = re.compile(r"\bentity\s+work\.(\w+)", re.IGNORECASE)
USE_DEP_RE = re.compile(r"\buse\s+work\.(\w+)", re.IGNORECASE)


def strip_comments(text: str) -> str:
    """Remove os comentários de linha de um texto VHDL.

    Parameters
    ----------
    text : str
        O conteúdo de um arquivo.

    Returns
    -------
    str
        O texto sem os comentários.
    """
    return re.sub(r"--[^\n]*", "", text)


def _scan_file(
    f: Path,
    text: str,
    unit_file: dict[str, Path],
    file_deps: dict[Path, set[str]],
) -> None:
    """Registra as unidades de projeto que um arquivo declara e usa.

    Parameters
    ----------
    f : Path
        O arquivo de onde o texto foi lido.
    text : str
        O conteúdo do arquivo.
    unit_file : dict of {str: Path}
        Liga o nome de uma unidade ao arquivo que a declara; atualizado
        no próprio objeto.
    file_deps : dict of {Path: set of str}
        Liga um arquivo aos nomes das unidades de que ele depende;
        atualizado no próprio objeto.
    """
    text = strip_comments(text)
    for m in ENTITY_DECL_RE.finditer(text):
        unit_file[m.group(1).lower()] = f

    for m in PACKAGE_DECL_RE.finditer(text):
        name = m.group(1).lower()
        if name != "body":
            unit_file[name] = f

    deps = file_deps.setdefault(f, set())
    deps.update(m.group(1).lower() for m in ENTITY_DEP_RE.finditer(text))
    deps.update(m.group(1).lower() for m in USE_DEP_RE.finditer(text))


def _local_deps(
    file: Path,
    unit_file: dict[str, Path],
    file_deps: dict[Path, set[str]],
    file_set: set[Path],
) -> Iterator[Path]:
    """Entrega os arquivos de `file_set` de que `file` depende."""
    for dep_name in sorted(file_deps.get(file, set())):
        dep_file = unit_file.get(dep_name)
        if dep_file is not None and dep_file != file and dep_file in file_set:
            yield dep_file


def _dependency_order(
    files: list[Path],
    unit_file: dict[str, Path],
    file_deps: dict[Path, set[str]],
) -> list[Path]:
    """Ordena os arquivos em profundidade, com as dependências primeiro.

    Parameters
    ----------
    files : list of Path
        Os arquivos a ordenar; o percurso segue a ordem deles.
    unit_file : dict of {str: Path}
        Liga o nome de uma unidade ao arquivo que a declara.
    file_deps : dict of {Path: set of str}
        Liga um arquivo aos nomes das unidades de que ele depende.

    Returns
    -------
    list of Path
        `files`, cada um depois dos arquivos de que depende; um ciclo é
        quebrado arbitrariamente.
    """
    file_set = set(files)
    visited: set[Path] = set()
    visiting: set[Path] = set()
    result: list[Path] = []

    def visit(f: Path) -> None:
        if f in visited or f in visiting:
            return
        visiting.add(f)
        for dep_file in _local_deps(f, unit_file, file_deps, file_set):
            visit(dep_file)
        visiting.discard(f)
        visited.add(f)
        result.append(f)

    for f in files:
        visit(f)

    return result


def topo_sort(files: list[Path]) -> list[Path]:
    """Ordena arquivos VHDL com as dependências `work.*` primeiro.

    Parameters
    ----------
    files : list of Path
        Arquivos fonte VHDL a ordenar. Uma dependência cujo arquivo não
        está em `files` é ignorada, e um arquivo ilegível é pulado, mas
        ainda aparece na saída.

    Returns
    -------
    list of Path
        `files`, reordenados para que as dependências `work.*` de cada
        arquivo (segundo a análise por regex deste módulo das
        declarações e referências de entidades e pacotes) apareçam antes
        dele. O percurso começa de `files` em ordem alfabética, então o
        resultado é o mesmo entre execuções para o mesmo conjunto de
        entrada. Um ciclo de dependência é quebrado arbitrariamente em
        vez de gerar erro; o próprio GHDL recusa na análise uma
        dependência circular de verdade, com um erro mais claro do que
        este módulo daria.
    """
    return dependency_sorted(sorted(files))


def dependency_sorted(files: list[Path]) -> list[Path]:
    """Põe cada arquivo depois das dependências e mantém a ordem dada.

    Parameters
    ----------
    files : list of Path
        Arquivos fonte VHDL, na ordem a manter. Um que já está depois de
        tudo de que depende fica onde está.

    Returns
    -------
    list of Path
        `files`, com cada dependência movida para antes de quem a usa.
    """
    unit_file: dict[str, Path] = {}
    file_deps: dict[Path, set[str]] = {}

    for f in files:
        try:
            text = f.read_text()
        except OSError, UnicodeDecodeError:
            continue
        _scan_file(f, text, unit_file, file_deps)

    return _dependency_order(files, unit_file, file_deps)
