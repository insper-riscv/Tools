"""Check the Markdown files of a repository against the guide."""

import fnmatch
from pathlib import Path
from typing import NamedTuple

from riscv_tools.markdown_style import rules as rule
from riscv_tools.markdown_style.config import Pairs, Rules, load_rules

_SELECTOR_FILES = ("README", "CONTRIBUTING")
# A file in these folders is of one language, so it has no `.en.md`
# twin beside it; the two trees mirror each other instead.
_LANGUAGE_FOLDERS = frozenset({"pt-br", "en"})
_PORTUGUESE_DOCS = "/docs/pt-br/"
_ENGLISH_DOCS = "/docs/en/"


class Issue(NamedTuple):
    """A problem of a Markdown file.

    Attributes
    ----------
    path : str
        The file, relative to the repository root.
    line : int
        The line, 0 for the file as a whole.
    rule : str
        The name of the rule.
    message : str
        What is wrong.
    """

    path: str
    line: int
    rule: str
    message: str


def _file_problems(
    name: str, text: str, enabled: frozenset[str]
) -> list[rule.Problem]:
    """Apply the rules that look at one file.

    Parameters
    ----------
    name : str
        The file name without folders.
    text : str
        The content.
    enabled : frozenset of str
        The names of the rules that are on.

    Returns
    -------
    list of Problem
        The problems, in the order of the rules.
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
    """Give the other half of a file that exists in two languages.

    Parameters
    ----------
    path : str
        The path of the file.
    pairs : Pairs
        The settings of the rule.

    Returns
    -------
    tuple of str and bool or None
        The path of the other half and whether it has to exist, or None
        when the file is not the half that is checked. A document of
        `docs/pt-br` is compared with the one of `docs/en` only when
        both exist (`check-tree` asks for the two).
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
    """Compare one file with its other half."""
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
    """Tell whether a glob leaves a file out.

    A glob that starts with `**/` also matches at the root.
    """
    return any(
        fnmatch.fnmatch(path, glob)
        or fnmatch.fnmatch(path, glob.removeprefix("**/"))
        for glob in globs
    )


def check_markdown(
    root: Path, files: list[str], settings: Path
) -> list[Issue]:
    """Check Markdown files against the rules of `markdown.yaml`.

    Parameters
    ----------
    root : Path
        The repository root.
    files : list of str
        The files to check, relative to the root.
    settings : Path
        The `markdown.yaml` with the rules.

    Returns
    -------
    list of Issue
        The problems of every file the settings do not exclude.

    Raises
    ------
    ValueError
        The settings name a rule that does not exist.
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
