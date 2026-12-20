"""Confere se cada entidade de `src/` tem teste e, se devido, prova.

A regra de cobertura da árvore alvo (seção 4.2 do plano de
reorganização): cada entidade do RTL tem uma entrada no
`tests/python/tests.json` cujo topo é essa entidade (ou o testbench
dela, `<nome>_tb`) e cujas fontes incluem o arquivo dela, e cada
entidade citada na tabela de provas tem a prova em `formal/`:
`<nome>.sv`, `<nome>_props.sv` ou `<nome>/props.sv`, ou os arquivos que
a tabela citar para ela.

O `paths.yaml` do repositório traz os dados numa seção `coverage` de
`tree`:

```yaml
tree:
  coverage:
    formal:
      sdram_arbiter: []
      axi_master_bridge: [formal/axi_master/props.sv]
    exceptions:
      boot_memory_shell: envolve um IP do Quartus, coberto pela síntese
```

Uma exceção dispensa só o teste, nunca a prova, e nunca é aceita sem a
justificativa.
"""

import json
import re
from pathlib import Path
from typing import Any, cast

from riscv_tools.repo_walk import list_files
from riscv_tools.vhdl_sort import strip_comments
from riscv_tools.vhdl_style import is_generated_ip

_ENTITY = re.compile(
    r"^\s*entity\s+(\w+)\s+is\b", re.IGNORECASE | re.MULTILINE
)
_MODEL_FOLDERS = frozenset({"sim", "tests"})
RTL_ROOTS = ("src", "base/src")
_TESTS = Path("tests/python/tests.json")


def rtl_entities(root: Path) -> dict[str, str]:
    """Acha as entidades do RTL em `src/` e `base/src/`.

    Modelos de simulação e wrappers (pastas `sim` e `tests`), código de
    terceiros e IPs do Quartus não são RTL e ficam de fora.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    dict of str to str
        O arquivo de cada entidade, relativo à raiz, indexado pelo nome
        da entidade em minúsculas.
    """
    found: dict[str, str] = {}
    paths = [p for base in RTL_ROOTS for p in list_files(root, ".vhd", base)]
    for path in paths:
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        if _MODEL_FOLDERS & set(relative.split("/")[:-1]):
            continue
        if is_generated_ip(relative, text):
            continue
        for match in _ENTITY.finditer(strip_comments(text)):
            found[match.group(1).lower()] = relative
    return found


def _test_entries(root: Path) -> list[dict[str, Any]]:
    """Lê as entradas do `tests/python/tests.json`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of dict of str to Any
        As entradas; vazio quando o arquivo falta, está vazio ou
        malformado (o `check-paths` e a execução dos testes relatam um
        arquivo quebrado).
    """
    manifest = root / _TESTS
    if not manifest.is_file():
        return []
    try:
        data = json.loads(manifest.read_text())
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    return [
        cast("dict[str, Any]", entry)
        for entry in cast("dict[str, Any]", data).values()
        if isinstance(entry, dict)
    ]


def _tested(entries: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Indexa os topos dos testes com as fontes deles.

    Parameters
    ----------
    entries : list of dict of str to Any
        As entradas do `tests.json`.

    Returns
    -------
    dict of str to set of str
        Para cada topo em minúsculas, as fontes dos testes que o têm. Um
        testbench com o nome da entidade (`<nome>_tb`) conta como ela.
    """
    index: dict[str, set[str]] = {}
    for entry in entries:
        top = str(entry.get("toplevel", "")).lower().removesuffix("_tb")
        sources = entry.get("sources", [])
        listed = (
            cast("list[Any]", sources) if isinstance(sources, list) else []
        )
        index.setdefault(top, set()).update(str(item) for item in listed)
    return index


def _section(config: dict[str, Any]) -> dict[str, Any]:
    """Lê a seção `coverage` da configuração `tree`.

    Parameters
    ----------
    config : dict of str to Any
        A seção `tree` do `paths.yaml`.

    Returns
    -------
    dict of str to Any
        A seção, vazia quando não existe.
    """
    section = config.get("coverage")
    if not isinstance(section, dict):
        return {}
    return cast("dict[str, Any]", section)


def _exceptions(section: dict[str, Any]) -> dict[str, str]:
    """Lê as entidades dispensadas, com a justificativa.

    Parameters
    ----------
    section : dict of str to Any
        A seção `coverage`.

    Returns
    -------
    dict of str to str
        A justificativa de cada entidade dispensada, indexada pelo nome
        em minúsculas.
    """
    listed = section.get("exceptions", {})
    if not isinstance(listed, dict):
        return {}
    return {
        str(name).lower(): str(why or "").strip()
        for name, why in cast("dict[Any, Any]", listed).items()
    }


def _proof_files(files: Any) -> list[str]:
    """Lê os arquivos de prova citados para uma entidade.

    Parameters
    ----------
    files : Any
        Um nome de arquivo ou uma lista deles.

    Returns
    -------
    list of str
        Os nomes, ou uma lista vazia quando `files` não é nenhum dos
        dois.
    """
    named = [files] if isinstance(files, str) else files
    if not isinstance(named, list):
        return []
    return [str(item) for item in cast("list[Any]", named)]


def _formal(section: dict[str, Any]) -> dict[str, list[str]]:
    """Lê as entidades que precisam ter prova.

    Parameters
    ----------
    section : dict of str to Any
        A seção `coverage`: uma lista de nomes de entidade, ou um mapa
        do nome para os arquivos de prova quando eles não seguem a
        nomeação de `_candidates`.

    Returns
    -------
    dict of str to list of str
        Os arquivos de prova citados para cada entidade (vazio para os
        nomes padrão), indexados pelo nome da entidade em minúsculas.
    """
    listed = section.get("formal", [])
    if isinstance(listed, list):
        return {str(name).lower(): [] for name in cast("list[Any]", listed)}
    if not isinstance(listed, dict):
        return {}
    found: dict[str, list[str]] = {}
    for name, files in cast("dict[Any, Any]", listed).items():
        found[str(name).lower()] = _proof_files(files)
    return found


def _candidates(name: str) -> list[str]:
    """Lista os lugares padrão da prova de uma entidade.

    Parameters
    ----------
    name : str
        O nome da entidade em minúsculas.

    Returns
    -------
    list of str
        Os caminhos relativos à raiz.
    """
    return [
        f"formal/{name}.sv",
        f"formal/{name}_props.sv",
        f"formal/{name}/props.sv",
    ]


def _formal_problems(
    root: Path,
    proofs: dict[str, list[str]],
    entities: dict[str, str],
) -> list[str]:
    """Relata as provas que faltam.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    proofs : dict of str to list of str
        A tabela de provas.
    entities : dict of str to str
        As entidades do RTL.

    Returns
    -------
    list of str
        Um problema para cada prova que não nomeia entidade nenhuma ou
        não tem arquivo.
    """
    problems: list[str] = []
    for name, files in proofs.items():
        if name not in entities:
            problems.append(f"formal {name} names no entity of src/")
        elif files:
            problems.extend(
                f"missing {path}, the proof of {name}"
                for path in files
                if not (root / path).is_file()
            )
        elif not any((root / path).is_file() for path in _candidates(name)):
            problems.append(
                f"missing {' or '.join(_candidates(name))}, "
                f"the proof of {name}"
            )
    return problems


def _test_problems(
    entities: dict[str, str], tested: dict[str, set[str]], skip: set[str]
) -> list[str]:
    """Relata as entidades sem teste próprio.

    Parameters
    ----------
    entities : dict of str to str
        As entidades do RTL e os arquivos delas.
    tested : dict of str to set of str
        Os topos do `tests.json` e as fontes deles.
    skip : set of str
        As entidades dispensadas.

    Returns
    -------
    list of str
        Um problema para cada entidade não coberta.
    """
    problems: list[str] = []
    for name, file in sorted(entities.items()):
        if name in skip:
            continue
        if name not in tested:
            problems.append(
                f"{name} ({file}) has no entry in {_TESTS} with it as toplevel"
            )
        elif file not in tested[name]:
            problems.append(
                f"{name}: the test in {_TESTS} does not list {file} "
                "in its sources"
            )
    return problems


def rule_entity_coverage(
    root: Path, _kind: str, config: dict[str, Any]
) -> list[str]:
    """Relata entidades sem teste e provas que faltam.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    config : dict of str to Any
        A seção `tree`, com o `coverage` opcional.

    Returns
    -------
    list of str
        Um problema para cada entidade sem teste, cada prova citada sem
        o arquivo, cada dispensa sem justificativa e cada dispensa ou
        prova de uma entidade que não existe.
    """
    section = _section(config)
    entities = rtl_entities(root)
    excused = _exceptions(section)
    problems = _test_problems(
        entities, _tested(_test_entries(root)), set(excused)
    )
    problems.extend(
        f"exception {name} has no justification"
        for name, why in sorted(excused.items())
        if not why
    )
    problems.extend(
        f"exception {name} names no entity of src/"
        for name in sorted(excused)
        if name not in entities
    )
    problems.extend(_formal_problems(root, _formal(section), entities))
    return problems
