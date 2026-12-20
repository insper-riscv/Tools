"""Confere os arquivos Markdown de um repositório contra o guia."""

import fnmatch
from pathlib import Path
from typing import NamedTuple

from riscv_tools.markdown_style import rules as rule
from riscv_tools.markdown_style.config import Pairs, Rules, load_rules

_SELECTOR_FILES = ("README", "CONTRIBUTING")
# Um arquivo nestas pastas é de uma só língua, então não tem um par
# `.en.md` ao lado. As duas árvores se espelham.
_LANGUAGE_FOLDERS = frozenset({"pt-br", "en"})
_PORTUGUESE_DOCS = "/docs/pt-br/"
_ENGLISH_DOCS = "/docs/en/"


class Issue(NamedTuple):
    """Um problema de um arquivo Markdown.

    Attributes
    ----------
    path : str
        O arquivo, relativo à raiz do repositório.
    line : int
        A linha, 0 para o arquivo como um todo.
    rule : str
        O nome da regra.
    message : str
        O que está errado.
    """

    path: str
    line: int
    rule: str
    message: str


def _file_problems(
    name: str, text: str, enabled: frozenset[str]
) -> list[rule.Problem]:
    """Aplica as regras que olham um só arquivo.

    Parameters
    ----------
    name : str
        O nome do arquivo sem as pastas.
    text : str
        O conteúdo.
    enabled : frozenset of str
        Os nomes das regras ligadas.

    Returns
    -------
    list of Problem
        Os problemas, na ordem das regras.
    """
    checks: list[tuple[str, list[rule.Problem]]] = [
        ("no-em-dash", rule.check_em_dash(text)),
        ("one-colon-per-sentence", rule.check_colons(text)),
        ("numbered-sections", rule.check_sections(text)),
        ("numbered-sections", rule.check_title(text)),
        (
            "language-selector",
            rule.check_selector(text, name, _SELECTOR_FILES),
        ),
        ("footer", rule.check_footer(text)),
        ("code-fence-language", rule.check_fences(text)),
    ]
    return [p for key, found in checks if key in enabled for p in found]


def _mirror(path: str, pairs: Pairs) -> tuple[str, bool] | None:
    """Devolve a outra metade de um arquivo que existe em duas línguas.

    Parameters
    ----------
    path : str
        O caminho do arquivo.
    pairs : Pairs
        As opções da regra.

    Returns
    -------
    tuple of str and bool or None
        O caminho da outra metade e se ela precisa existir, ou None
        quando o arquivo não é a metade conferida. Um documento de
        `docs/pt-br` é comparado com o de `docs/en` só quando os dois
        existem (o `check-tree` pede os dois).
    """
    if f"/{path}".find(_PORTUGUESE_DOCS) >= 0:
        twin = f"/{path}".replace(_PORTUGUESE_DOCS, _ENGLISH_DOCS, 1)
        return twin[1:], False
    folder, slash, name = path.rpartition("/")
    if _LANGUAGE_FOLDERS.intersection(folder.split("/")):
        return None
    english = name.endswith(pairs.suffix)
    stem = name.removesuffix(pairs.suffix if english else ".md")
    if stem not in pairs.files:
        return None
    other = f"{stem}.md" if english else f"{stem}{pairs.suffix}"
    return f"{folder}{slash}{other}", True


def _pair_issue(root: Path, path: str, pairs: Pairs) -> Issue | None:
    """Compara um arquivo com a outra metade dele."""
    found = _mirror(path, pairs)
    if found is None:
        return None
    twin, required = found
    if not (root / twin).is_file():
        message = f"{twin} is missing"
        return Issue(path, 0, "mirrored-pairs", message) if required else None
    if path.endswith(pairs.suffix):
        return None
    here = rule.shape((root / path).read_text())
    there = rule.shape((root / twin).read_text())
    if here == there:
        return None
    return Issue(
        path,
        0,
        "mirrored-pairs",
        f"{path} has {here} (sections, tables, blocks) and {twin} has {there}",
    )


def _excluded(path: str, globs: tuple[str, ...]) -> bool:
    """Diz se um glob deixa um arquivo de fora.

    Um glob que começa com `**/` também casa na raiz.
    """
    return any(
        fnmatch.fnmatch(path, glob)
        or fnmatch.fnmatch(path, glob.removeprefix("**/"))
        for glob in globs
    )


def check_markdown(
    root: Path, files: list[str], settings: Path
) -> list[Issue]:
    """Confere arquivos Markdown contra as regras do `markdown.yaml`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    files : list of str
        Os arquivos a conferir, relativos à raiz.
    settings : Path
        O `markdown.yaml` com as regras.

    Returns
    -------
    list of Issue
        Os problemas de todos os arquivos que as opções não excluem.

    Raises
    ------
    ValueError
        As opções nomeiam uma regra que não existe.
    """
    config: Rules = load_rules(settings)
    kept = [path for path in files if not _excluded(path, config.exclude)]
    issues: list[Issue] = []
    for path in kept:
        text = (root / path).read_text()
        name = path.rsplit("/", 1)[-1]
        issues.extend(
            Issue(path, found.line, found.rule, found.message)
            for found in _file_problems(name, text, config.enabled)
        )
    if "mirrored-pairs" in config.enabled:
        issues.extend(
            issue
            for path in kept
            if (issue := _pair_issue(root, path, config.pairs))
        )
    return issues
