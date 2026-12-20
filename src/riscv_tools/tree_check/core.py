"""Confere se um repositório segue o layout comum a todos eles.

Cada regra olha um aspecto da árvore e devolve uma lista de problemas.
Uma regra vale para alguns tipos de repositório.

| Regra               | O que confere                           |
| ------------------- | --------------------------------------- |
| `standard-files`    | Os arquivos que todo repositório do     |
|                     | tipo dele tem                           |
| `language-pairs`    | `README`, `CONTRIBUTING` e `AUTHORS`    |
|                     | nos dois idiomas, e todo arquivo de     |
|                     | `docs/pt-br` espelhado em `docs/en`     |
| `vhdl-location`     | Nenhum `.vhd` fora de `src/`,           |
|                     | `base/src/` e `tests/vhdl/`             |
| `common-submodule`  | Common-Components montado em            |
|                     | `src/common`                            |
| `folder-names`      | Nomes de pasta em minúsculas, sem       |
|                     | espaços nem acentos                     |
| `entity-coverage`   | Um teste para cada entidade de `src/` e |
|                     | uma prova para as citadas no            |
|                     | `paths.yaml`                            |
| `manifest`          | O manifesto `provides` do `paths.yaml`  |
|                     | lista todo `.vhd` de `src/` uma vez, só |
|                     | arquivos que existem, e dependências    |
|                     | sem ciclo (pulada sem o manifesto)      |
| `provides-required` | Um repositório VHDL declara `provides`  |
|                     | (`tree.require_provides` decide nos     |
|                     | outros tipos)                           |
| `vhdl-style`        | Opcional: o guia de estilo VHDL, como o |
|                     | `check-vhdl-style` o confere            |
| `purity`            | Opcional: nenhum nome de placa, família |
|                     | de FPGA ou primitiva de fabricante fora |
|                     | das pastas de fabricante (`altera/`,    |
|                     | `boards/`)                              |

O `paths.yaml` do repositório pode ter uma seção `tree` para nomear as
pastas que são identificadores da ISA ou de um periférico e que por isso
mantêm as maiúsculas (`I`, `Zicsr`, `UART`):

```yaml
tree:
  identifier_folders: [I, M, Zicsr, ISA]
```

A regra opcional só roda quando `only` a cita.
"""

import configparser
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

from riscv_tools.repo_walk import directories, list_files, tree_config
from riscv_tools.tree_check.coverage import rule_entity_coverage
from riscv_tools.tree_check.manifest import (
    rule_manifest,
    rule_provides_required,
)
from riscv_tools.tree_check.purity import rule_purity
from riscv_tools.vhdl_style import check_vhdl_style

KINDS = (
    "common-components",
    "core",
    "memory",
    "peripherals",
    "top",
    "tests",
    "certification",
    "infra",
    "tools",
)
_VHDL_KINDS = frozenset(
    {"common-components", "core", "memory", "peripherals", "top"}
)
_COMMON_MOUNT_KINDS = frozenset({"core", "memory", "peripherals"})
_FORMAL_KINDS = frozenset({"core", "memory", "peripherals", "top"})

STANDARD_FILES = (
    ".gitignore",
    "AUTHORS.md",
    "AUTHORS.en.md",
    "CITATION.cff",
    "CONTRIBUTING.md",
    "CONTRIBUTING.en.md",
    "LICENSE",
    "README.md",
    "README.en.md",
    ".github/workflows",
)
VHDL_FILES = (
    "Makefile",
    "paths.yaml",
    "pyproject.toml",
    "uv.lock",
    "src",
    "tests/python/runner.py",
    "tests/python/tests.json",
    "tests/python/unittests",
)
FORMAL_FILES = ("formal/run.py",)
# O runner de shell que as provas tinham antes do `run.py`; ainda é
# aceito para os repositórios poderem migrar um de cada vez.
FORMAL_LEGACY_FILES = ("formal/run.sh",)
_LANGUAGE_PAIRS = ("README", "CONTRIBUTING", "AUTHORS")
_DOCS = Path("docs")
_PT = "pt-br"
_EN = "en"
_COMMON_PATH = "src/common"
_COMMON_REPOSITORY = "Common-Components"
_VHDL_ROOTS = ("src", "base/src", "tests/vhdl")
_FOLDER_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]*")

Rule = Callable[[Path, str, dict[str, Any]], list[str]]


def _rule_standard_files(
    root: Path, kind: str, _config: dict[str, Any]
) -> list[str]:
    """Relata os arquivos que todo repositório do tipo precisa ter.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    kind : str
        O tipo de repositório.
    _config : dict of str to Any
        A seção `tree`; não usada por esta regra.

    Returns
    -------
    list of str
        Um problema para cada arquivo ou pasta que falta.
    """
    required: list[str] = list(STANDARD_FILES)
    if kind in _VHDL_KINDS:
        required.extend(VHDL_FILES)
    problems = [
        f"missing {path}" for path in required if not (root / path).exists()
    ]
    runners = (*FORMAL_FILES, *FORMAL_LEGACY_FILES)
    if kind in _FORMAL_KINDS and not any((root / p).exists() for p in runners):
        problems.extend(f"missing {path}" for path in FORMAL_FILES)
    return problems


def _markdown(folder: Path) -> set[str]:
    """Lista os arquivos Markdown de uma pasta, relativos a ela.

    Parameters
    ----------
    folder : Path
        A pasta a listar.

    Returns
    -------
    set of str
        Os caminhos relativos em formato POSIX, sem os pares `.en.md`
        (dentro de uma pasta de idioma um documento não precisa deles,
        como no `check-guides`); vazio quando a pasta não existe.
    """
    if not folder.is_dir():
        return set()
    return {
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*.md")
        if not path.name.endswith(".en.md")
    }


def _rule_language_pairs(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Relata documentos que existem num idioma e não no outro.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    _config : dict of str to Any
        A seção `tree`; não usada por esta regra.

    Returns
    -------
    list of str
        Um problema para cada documento sem o par.
    """
    problems: list[str] = []
    for stem in _LANGUAGE_PAIRS:
        portuguese = (root / f"{stem}.md").is_file()
        english = (root / f"{stem}.en.md").is_file()
        if portuguese != english:
            missing = f"{stem}.en.md" if portuguese else f"{stem}.md"
            problems.append(f"missing {missing}, the pair of its other half")
    portuguese_docs = _markdown(root / _DOCS / _PT)
    english_docs = _markdown(root / _DOCS / _EN)
    problems.extend(
        f"missing {_DOCS / _EN / name}, mirror of {_PT}"
        for name in sorted(portuguese_docs - english_docs)
    )
    problems.extend(
        f"missing {_DOCS / _PT / name}, mirror of {_EN}"
        for name in sorted(english_docs - portuguese_docs)
    )
    return problems


def _rule_vhdl_location(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Relata arquivos VHDL fora das pastas feitas para eles.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    _config : dict of str to Any
        A seção `tree`; não usada por esta regra.

    Returns
    -------
    list of str
        Um problema para cada `.vhd` fora de `src/`, `base/src/` e
        `tests/vhdl/`.
    """
    problems: list[str] = []
    for path in list_files(root, ".vhd"):
        relative = path.relative_to(root).as_posix()
        if not any(relative.startswith(f"{base}/") for base in _VHDL_ROOTS):
            problems.append(
                f"{relative} is outside src/, base/src/ and tests/vhdl/"
            )
    return problems


def _submodule_paths(root: Path) -> dict[str, str]:
    """Lê os submódulos que um repositório declara.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    dict of str to str
        A URL de cada submódulo, indexada pelo caminho; vazio quando não
        há `.gitmodules`.
    """
    gitmodules = root / ".gitmodules"
    if not gitmodules.is_file():
        return {}
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(gitmodules.read_text())
    return {
        parser.get(section, "path"): parser.get(section, "url", fallback="")
        for section in parser.sections()
        if parser.has_option(section, "path")
    }


def _rule_common_submodule(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Relata um repositório que não monta o Common-Components.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    _config : dict of str to Any
        A seção `tree`; não usada por esta regra.

    Returns
    -------
    list of str
        Um problema quando `src/common` não é um submódulo do
        Common-Components.
    """
    url = _submodule_paths(root).get(_COMMON_PATH)
    if url is None:
        return [f"{_COMMON_PATH} is not declared in .gitmodules"]
    if not url.removesuffix(".git").endswith(_COMMON_REPOSITORY):
        return [f"{_COMMON_PATH} points at {url}, not {_COMMON_REPOSITORY}"]
    return []


def _rule_folder_names(
    root: Path, _kind: str, config: dict[str, Any]
) -> list[str]:
    """Relata pastas cujo nome uma ferramenta de build quebraria.

    O Quartus (Tcl), o GHDL e o Make tratam o espaço como separador,
    então um nome de pasta é minúsculo, com `-`, `_` ou `.`. As pastas
    listadas em `identifier_folders` no `paths.yaml` nomeiam a ISA ou um
    periférico e são aceitas como estão.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    config : dict of str to Any
        A seção `tree`, com o `identifier_folders` opcional.

    Returns
    -------
    list of str
        Um problema para cada pasta com nome não aceito.
    """
    listed = config.get("identifier_folders", [])
    identifiers = (
        {str(name) for name in cast("list[Any]", listed)}
        if isinstance(listed, list)
        else set[str]()
    )
    return [
        f"{directory.relative_to(root).as_posix()}: use lowercase letters,"
        " digits, hyphens, underscores and dots, with no space or accent"
        for directory in directories(root)
        if directory.name not in identifiers
        and not _FOLDER_NAME.fullmatch(directory.name)
    ]


def _rule_vhdl_style(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Relata as violações do guia de estilo VHDL.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    _config : dict of str to Any
        A seção `tree`; a checagem de estilo lê a própria parte.

    Returns
    -------
    list of str
        Um problema para cada violação, como o `check-vhdl-style`
        relata.
    """
    return check_vhdl_style(root)


_RULES: dict[str, tuple[Rule, frozenset[str]]] = {
    "standard-files": (_rule_standard_files, frozenset(KINDS)),
    "language-pairs": (_rule_language_pairs, frozenset(KINDS)),
    "vhdl-location": (_rule_vhdl_location, _VHDL_KINDS),
    "common-submodule": (_rule_common_submodule, _COMMON_MOUNT_KINDS),
    "folder-names": (_rule_folder_names, _VHDL_KINDS),
    "vhdl-style": (_rule_vhdl_style, _VHDL_KINDS),
    "purity": (rule_purity, _VHDL_KINDS),
    "entity-coverage": (rule_entity_coverage, _VHDL_KINDS),
    "manifest": (rule_manifest, _VHDL_KINDS),
    "provides-required": (rule_provides_required, frozenset(KINDS)),
}
# Regras que só rodam quando o `--only` as cita: a checagem de estilo
# tem o próprio passo de CI, e um repositório liga a `purity` quando os
# nomes de fabricante dele estão dentro das pastas de fabricante, então
# a execução padrão deixa as duas de fora.
_OPT_IN = frozenset({"vhdl-style", "purity"})


def rule_names(kind: str) -> list[str]:
    """Lista as regras que valem para um tipo de repositório.

    Parameters
    ----------
    kind : str
        Um dos `KINDS`.

    Returns
    -------
    list of str
        Os nomes das regras, na ordem em que rodam, sem as opcionais
        (veja `opt_in_rules`).

    Raises
    ------
    ValueError
        Se o tipo for desconhecido.
    """
    if kind not in KINDS:
        raise ValueError(
            f"unknown kind {kind!r}; use one of {', '.join(KINDS)}"
        )
    return [
        name
        for name, (_, kinds) in _RULES.items()
        if kind in kinds and name not in _OPT_IN
    ]


def opt_in_rules(kind: str) -> list[str]:
    """Lista as regras que só rodam quando o `--only` as cita.

    Parameters
    ----------
    kind : str
        Um dos `KINDS`.

    Returns
    -------
    list of str
        As regras opcionais que valem para o tipo, que um repositório
        cita quando está pronto para elas.
    """
    return [
        name
        for name, (_, kinds) in _RULES.items()
        if kind in kinds and name in _OPT_IN
    ]


def check_tree(
    root: Path, kind: str, only: Sequence[str] | None = None
) -> list[str]:
    """Roda as regras de um tipo de repositório sobre a árvore dele.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    kind : str
        Um dos `KINDS`.
    only : sequence of str, optional
        As regras a rodar; por padrão, todas as do tipo. Um repositório
        que ainda não terminou a reorganização cita as regras que já
        cumpre.

    Returns
    -------
    list of str
        Uma linha para cada problema, `<regra> <mensagem>`; vazio quando
        a árvore está conforme.

    Raises
    ------
    ValueError
        Se o tipo ou o nome de uma regra for desconhecido, ou uma regra
        citada não valer para o tipo.
    """
    available = rule_names(kind)
    selected = available if only is None else list(only)
    available = [*available, *opt_in_rules(kind)]
    for name in selected:
        if name not in available:
            raise ValueError(
                f"rule {name!r} does not apply to {kind}; "
                f"use one of {', '.join(available)}"
            )
    config = tree_config(root)
    problems: list[str] = []
    for name in selected:
        rule, _ = _RULES[name]
        problems.extend(f"{name} {line}" for line in rule(root, kind, config))
    return problems
