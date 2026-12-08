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
        (
            "language-selector",
            rule.check_selector(text, name, _SELECTOR_FILES),
        ),
        ("footer", rule.check_footer(text)),
        ("code-fence-language", rule.check_fences(text)),
    ]
    return [p for key, found in checks if key in enabled for p in found]


def _mirror(path: str, pairs: Pairs) -> str | None:
    """Give the English twin of a Portuguese file that has one.

    Parameters
    ----------
    path : str
        The path of the file.
    pairs : Pairs
        The settings of the rule.

    Returns
    -------
    str or None
        The path of the twin, or None when the file is not in a pair or
        is in the folder of one language (`docs/pt-br`, `docs/en`).
    """
    folder, _, name = path.rpartition("/")
    if _LANGUAGE_FOLDERS.intersection(folder.split("/")):
        return None
    stem = name.removesuffix(".md")
    if name.endswith(pairs.suffix) or stem not in pairs.files:
        return None
    twin = f"{stem}{pairs.suffix}"
    return f"{folder}/{twin}" if folder else twin


def _pair_issues(root: Path, files: list[str], pairs: Pairs) -> list[Issue]:
    """Check that the two halves of each pair have the same shape.

    Parameters
    ----------
    root : Path
        The repository root.
    files : list of str
        The Markdown files, relative to the root.
    pairs : Pairs
        The settings of the rule.

    Returns
    -------
    list of Issue
        One issue for each pair that differs or lacks a half.
    """
    issues: list[Issue] = []
    for path in files:
        twin = _mirror(path, pairs)
        if twin is None:
            continue
        if not (root / twin).is_file():
            issues.append(
                Issue(path, 0, "mirrored-pairs", f"{twin} is missing")
            )
            continue
        here = rule.shape((root / path).read_text())
        there = rule.shape((root / twin).read_text())
        if here != there:
            issues.append(
                Issue(
                    path,
                    0,
                    "mirrored-pairs",
                    f"{path} has {here} (sections, tables, blocks) and "
                    f"{twin} has {there}",
                )
            )
    return issues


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
    kept = [
        path
        for path in files
        if not any(fnmatch.fnmatch(path, glob) for glob in config.exclude)
    ]
    issues: list[Issue] = []
    for path in kept:
        text = (root / path).read_text()
        name = path.rsplit("/", 1)[-1]
        issues.extend(
            Issue(path, found.line, found.rule, found.message)
            for found in _file_problems(name, text, config.enabled)
        )
    if "mirrored-pairs" in config.enabled:
        issues.extend(_pair_issues(root, kept, config.pairs))
    return issues
