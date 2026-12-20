"""As regras do guia de Markdown que um programa confere."""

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
    """Reduz os problemas à linha e à regra."""
    return [(p.line, p.rule) for p in problems]


def test_em_dash_is_found_outside_code_only() -> None:
    """Travessão na prosa é relatado. No código não é."""
    text = "a — b\n`x — y`\n```text\nz — w\n```\n"
    check_equal(_names(rule.check_em_dash(text)), [(1, "no-em-dash")])


def test_colons_are_counted_by_sentence_and_cell() -> None:
    """Dois dois-pontos na frase falham, fora código, URL e rótulo."""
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
    """Os títulos são numerados 1., 1.1., 2. em ordem."""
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
    """O topo do README precisa do seletor. O AUTHORS não."""
    files = ("README", "CONTRIBUTING")
    check_equal(len(rule.check_selector("# T\n", "README.md", files)), 1)
    check_equal(rule.check_selector("# T\n", "AUTHORS.md", files), [])
    check_equal(
        rule.check_selector(f"# T\n\n{SELECTOR}", "README.en.md", files), []
    )


def test_footer_is_the_last_line() -> None:
    """O documento termina com o copyright e o link para LICENSE."""
    check_equal(rule.check_footer(f"# T\n\n---\n\n{FOOTER}\n"), [])
    check_equal(_names(rule.check_footer("# T\n\ntext\n")), [(3, "footer")])


def test_fences_need_a_language() -> None:
    """Só a cerca de abertura precisa de uma. A de fecho não tem."""
    text = "```\nx\n```\n\n```bash\ny\n```\n"
    check_equal(_names(rule.check_fences(text)), [(1, "code-fence-language")])


def test_shape_counts_sections_tables_and_blocks() -> None:
    """A forma de um documento é o que um par espelhado compartilha."""
    text = "## 1. A\n| a |\n| - |\n| b |\n\n| c |\n```text\nx\n```\n"
    check_equal(rule.shape(text), (1, 2, 1))


def _write(root: Path, name: str, text: str) -> None:
    """Grava um arquivo de um repositório de teste."""
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def test_a_repository_that_follows_the_guide_has_no_issue(
    tmp_path: Path,
) -> None:
    """Um par de README espelhado que cumpre tudo passa limpo."""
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
    """Um README sem o gêmeo, ou com outra forma, falha."""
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
    """Os globs de `exclude` deixam um arquivo de terceiros de fora."""
    _write(tmp_path, "third/a.md", "# T — x\n")
    _write(tmp_path, "markdown.yaml", SETTINGS)
    check_false(
        check_markdown(tmp_path, ["third/a.md"], tmp_path / "markdown.yaml")
    )


def test_an_unknown_rule_is_an_error(tmp_path: Path) -> None:
    """Uma regra que o módulo não conhece é recusada, não ignorada."""
    _write(tmp_path, "markdown.yaml", "rules:\n  no-such-rule: true\n")
    with pytest.raises(ValueError, match="no-such-rule"):
        load_rules(tmp_path / "markdown.yaml")


def test_a_readme_in_a_language_folder_has_no_twin(tmp_path: Path) -> None:
    """Um README em `docs/pt-br` dispensa o gêmeo `.en.md`."""
    body = f"# T\n\n{SELECTOR}\n## 1. A\n\n{FOOTER}\n"
    _write(tmp_path, "docs/pt-br/README.md", body)
    _write(tmp_path, "markdown.yaml", SETTINGS)
    settings = tmp_path / "markdown.yaml"
    check_false(check_markdown(tmp_path, ["docs/pt-br/README.md"], settings))


def test_a_shorter_fence_does_not_close_the_block() -> None:
    """Um bloco de quatro marcas guarda os de três dentro dele."""
    text = "````text\n```\na — b\n```\n````\nc — d\n"
    check_equal(_names(rule.check_em_dash(text)), [(6, "no-em-dash")])
    check_equal(rule.check_fences(text), [])
    check_equal(rule.shape(text), (0, 0, 1))


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Uma: frase que\ncontinua: aqui.\n", 2),
        ("- Uma: frase que\n  continua: aqui.\n", 2),
    ],
)
def test_a_sentence_over_two_lines_is_one(text: str, line: int) -> None:
    """Os dois-pontos de uma frase contam por todas as linhas dela."""
    check_equal(
        _names(rule.check_colons(text)), [(line, "one-colon-per-sentence")]
    )


@pytest.mark.parametrize(
    "text",
    [
        "Uma: frase.\nOutra: frase.\n",
        "- um: item\n- outro: item\n",
        "## 1. A: b\nTexto: aqui.\n",
        "Um `código: que\nquebra: a linha` e: fim.\n",
        "| **Rótulo:** um: valor |\n",
    ],
)
def test_colons_of_separate_units_are_not_added(text: str) -> None:
    """Item de lista, título, frase e rótulo contam sozinhos."""
    check_equal(rule.check_colons(text), [])


def test_a_subsection_needs_a_section() -> None:
    """`### 0.1.` não tem seção acima."""
    text = "# T\n### 0.1. A\n## 1. B\n"
    check_equal(_names(rule.check_sections(text)), [(2, "numbered-sections")])


def test_the_footer_has_to_link_the_license() -> None:
    """A palavra LICENSE sem link não basta."""
    text = "# T\n\nCopyright 2026 Insper. See LICENSE\n"
    check_equal(_names(rule.check_footer(text)), [(3, "footer")])


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Texto.\n\n# T\n", 3),
        ("# T\n\n# U\n", 3),
        ("## 1. A\n", 0),
        ('<h1 align="center">T</h1>\n\n# U\n', 3),
    ],
)
def test_one_title_on_the_first_line(text: str, line: int) -> None:
    """O arquivo tem um só `#`, e ele abre o arquivo."""
    check_equal(_names(rule.check_title(text)), [(line, "numbered-sections")])


@pytest.mark.parametrize(
    "text", ["# T\n\n```bash\n# comentário\n```\n", "Só texto.\n", ""]
)
def test_a_document_with_the_title_in_order(text: str) -> None:
    """`#` dentro de código não é título, e nota curta não precisa."""
    check_equal(rule.check_title(text), [])


def test_an_excluded_folder_at_the_root(tmp_path: Path) -> None:
    """`**/vendor/**` também casa um `vendor` na raiz."""
    _write(tmp_path, "vendor/a.md", "# T — x\n")
    _write(
        tmp_path,
        "markdown.yaml",
        'rules: {no-em-dash: true}\nexclude: ["**/vendor/**"]\n',
    )
    check_false(
        check_markdown(tmp_path, ["vendor/a.md"], tmp_path / "markdown.yaml")
    )


def test_the_documents_of_the_two_languages_have_one_shape(
    tmp_path: Path,
) -> None:
    """`docs/pt-br/x.md` é comparado com `docs/en/x.md`."""
    body = f"# T\n\n## 1. A\n\n{FOOTER}\n"
    _write(tmp_path, "docs/pt-br/a/x.md", body)
    _write(tmp_path, "docs/en/a/x.md", body + "\n## 2. B\n")
    _write(tmp_path, "docs/pt-br/y.md", body)
    _write(tmp_path, "markdown.yaml", SETTINGS)
    names = ["docs/pt-br/a/x.md", "docs/en/a/x.md", "docs/pt-br/y.md"]
    found = check_markdown(tmp_path, names, tmp_path / "markdown.yaml")
    check_equal(
        [(i.path, i.rule) for i in found if i.rule == "mirrored-pairs"],
        [("docs/pt-br/a/x.md", "mirrored-pairs")],
    )


def test_an_english_half_without_its_pair(tmp_path: Path) -> None:
    """Um `README.en.md` sozinho também é um par quebrado."""
    _write(tmp_path, "README.en.md", f"# T\n\n{SELECTOR}\n{FOOTER}\n")
    _write(tmp_path, "markdown.yaml", SETTINGS)
    found = check_markdown(
        tmp_path, ["README.en.md"], tmp_path / "markdown.yaml"
    )
    check_equal([i.message for i in found], ["README.md is missing"])


def test_the_label_of_a_numbered_item_does_not_count() -> None:
    """Rótulo em negrito abre item numerado como abre um parágrafo."""
    text = "2. **Troca**: roda pelo método\n   novo, assim: pronto.\n"
    check_equal(rule.check_colons(text), [])
