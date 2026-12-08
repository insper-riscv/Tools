"""The rules of the Markdown guide that a program checks."""

from pathlib import Path

import pytest
from support import check_equal, check_false

from riscv_tools.markdown_style import check_markdown, load_rules
from riscv_tools.markdown_style import rules as rule

FOOTER = "Copyright 2026 Insper. [Apache License](../LICENSE)"
SELECTOR = "\U0001f310 [Português](README.md) · [English](README.en.md)\n"
SETTINGS = """\
rules:
  no-em-dash: true
  one-colon-per-sentence: true
  numbered-sections: true
  language-selector: true
  footer: true
  code-fence-language: true
  mirrored-pairs:
    files: [README]
    suffix: ".en.md"
exclude:
  - "third/**"
"""


def _names(problems: list[rule.Problem]) -> list[tuple[int, str]]:
    """Reduce the problems to the line and the rule."""
    return [(p.line, p.rule) for p in problems]


def test_em_dash_is_found_outside_code_only() -> None:
    """A dash in prose is reported; one in code is not."""
    text = "a — b\n`x — y`\n```text\nz — w\n```\n"
    check_equal(_names(rule.check_em_dash(text)), [(1, "no-em-dash")])


def test_colons_are_counted_by_sentence_and_cell() -> None:
    """Two colons in a sentence fail; code, URLs and labels do not."""
    text = (
        "Uma: duas: frases.\n"
        "Uma: frase. Outra: frase.\n"
        "See https://x.org:80/a and `a:b:c` at 10:30.\n"
        "**Label:** um: dois.\n"
        "| a: b | c: d: e |\n"
        "| :--- | :--- |\n"
    )
    check_equal(
        _names(rule.check_colons(text)),
        [(1, "one-colon-per-sentence"), (5, "one-colon-per-sentence")],
    )


def test_sections_must_be_numbered_in_sequence() -> None:
    """Headings are numbered 1., 1.1., 2. in order."""
    text = "# Title\n## 1. A\n### 1.1. B\n### 1.3. C\n## 2. D\n## 4. E\n## F\n"
    check_equal(
        _names(rule.check_sections(text)),
        [
            (4, "numbered-sections"),
            (6, "numbered-sections"),
            (7, "numbered-sections"),
        ],
    )


def test_selector_is_asked_of_readme_and_contributing_only() -> None:
    """The top of README needs the selector; AUTHORS does not."""
    files = ("README", "CONTRIBUTING")
    check_equal(len(rule.check_selector("# T\n", "README.md", files)), 1)
    check_equal(rule.check_selector("# T\n", "AUTHORS.md", files), [])
    check_equal(
        rule.check_selector(f"# T\n\n{SELECTOR}", "README.en.md", files), []
    )


def test_footer_is_the_last_line() -> None:
    """The document ends with the copyright and the link to LICENSE."""
    check_equal(rule.check_footer(f"# T\n\n---\n\n{FOOTER}\n"), [])
    check_equal(_names(rule.check_footer("# T\n\ntext\n")), [(3, "footer")])


def test_fences_need_a_language() -> None:
    """Only the opening fence needs one; the closing fence has none."""
    text = "```\nx\n```\n\n```bash\ny\n```\n"
    check_equal(_names(rule.check_fences(text)), [(1, "code-fence-language")])


def test_shape_counts_sections_tables_and_blocks() -> None:
    """The shape of a document is what a mirrored pair shares."""
    text = "## 1. A\n| a |\n| - |\n| b |\n\n| c |\n```text\nx\n```\n"
    check_equal(rule.shape(text), (1, 2, 1))


def _write(root: Path, name: str, text: str) -> None:
    """Write a file of a test repository."""
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def test_a_repository_that_follows_the_guide_has_no_issue(
    tmp_path: Path,
) -> None:
    """A mirrored README pair with every rule met is clean."""
    body = f"# T\n\n{SELECTOR}\n## 1. A\n\n```bash\nx\n```\n\n{FOOTER}\n"
    _write(tmp_path, "README.md", body)
    _write(tmp_path, "README.en.md", body)
    _write(tmp_path, "markdown.yaml", SETTINGS)
    check_false(
        check_markdown(
            tmp_path, ["README.md", "README.en.md"], tmp_path / "markdown.yaml"
        )
    )


def test_mirrored_pairs_report_a_missing_or_different_half(
    tmp_path: Path,
) -> None:
    """A README without its twin, or with another shape, fails."""
    body = f"# T\n\n{SELECTOR}\n## 1. A\n\n{FOOTER}\n"
    _write(tmp_path, "README.md", body)
    _write(tmp_path, "markdown.yaml", SETTINGS)
    settings = tmp_path / "markdown.yaml"
    found = check_markdown(tmp_path, ["README.md"], settings)
    check_equal([i.message for i in found], ["README.en.md is missing"])
    _write(tmp_path, "README.en.md", body + "\n## 2. B\n")
    found = check_markdown(tmp_path, ["README.md"], settings)
    check_equal([i.rule for i in found], ["mirrored-pairs"])


def test_excluded_files_are_not_checked(tmp_path: Path) -> None:
    """The globs of `exclude` leave a third-party file out."""
    _write(tmp_path, "third/a.md", "# T — x\n")
    _write(tmp_path, "markdown.yaml", SETTINGS)
    check_false(
        check_markdown(tmp_path, ["third/a.md"], tmp_path / "markdown.yaml")
    )


def test_an_unknown_rule_is_an_error(tmp_path: Path) -> None:
    """A rule the module does not know is refused, not ignored."""
    _write(tmp_path, "markdown.yaml", "rules:\n  no-such-rule: true\n")
    with pytest.raises(ValueError, match="no-such-rule"):
        load_rules(tmp_path / "markdown.yaml")


def test_a_readme_in_a_language_folder_has_no_twin(tmp_path: Path) -> None:
    """A README in `docs/pt-br` needs no `.en.md` twin."""
    body = f"# T\n\n{SELECTOR}\n## 1. A\n\n{FOOTER}\n"
    _write(tmp_path, "docs/pt-br/README.md", body)
    _write(tmp_path, "markdown.yaml", SETTINGS)
    settings = tmp_path / "markdown.yaml"
    check_false(check_markdown(tmp_path, ["docs/pt-br/README.md"], settings))
