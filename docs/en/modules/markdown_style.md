# `markdown_style`

Checks the `.md` files of a repository against the rules of the Markdown guide of the organization that a machine can check. No external tool reads these rules, so Tools implements them. The module is the Markdown check of [guides](guides.md) and applies only to the files of the organization, without `vendor`, submodules and generated files.

## 1. Rules

The rules are the ones in the `referencias/markdown/markdown.yaml` file of the `.github`. A rule turned off in the file does not run, and a rule name the module does not know is an error.

| Rule | Check |
| :--- | :--- |
| `no-em-dash` | No em dash outside a code block |
| `one-colon-per-sentence` | At most one `:` per sentence of prose, even when it spans several lines, or table cell; code, URLs, times and the bold label that opens a paragraph do not count |
| `numbered-sections` | Every `##` and `###` starts with a number, in sequence (`## 1.`, `### 1.1.`, `## 2.`), with no subsection before the first section; a single `#`, on the first line |
| `language-selector` | `README` and `CONTRIBUTING` carry, in the first lines, the selector with the links to both versions |
| `footer` | The last line of the file is the copyright with the link to `LICENSE` |
| `code-fence-language` | Every opening fence of a code block carries the language |
| `mirrored-pairs` | `X.md` and `X.en.md` of the listed files both exist and have the same number of sections, tables and code blocks, which also holds between `docs/pt-br/X.md` and `docs/en/X.md` |

The content rules of the guide (history, status, redundancy, internal names) cannot be checked by a machine and stay in review.

## 2. Rules file

```yaml
rules:
  no-em-dash: true
  mirrored-pairs:
    files: [README, CONTRIBUTING, AUTHORS]
    suffix: ".en.md"
exclude:
  - "**/vendor/**"
```

The `exclude` key lists the globs of the files the rules ignore; a glob that starts with `**/` also matches at the root. `mirrored-pairs` takes the names without extension and the suffix of the English version. A file in the folder of one language (`docs/pt-br`, `docs/en`) is already of one language and has no `.en.md` twin; the two trees mirror each other.

## 3. Use

```python
from pathlib import Path

from riscv_tools.markdown_style import check_markdown

issues = check_markdown(Path("."), ["README.md"], Path("markdown.yaml"))
```

Each finding is an `Issue` with the file, the line (0 when it applies to the whole file), the name of the rule and the message. The command `riscv-tools check-guides --lang markdown` is the normal way to use it.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_markdown_style.py::test_em_dash_is_found_outside_code_only` | The dash in prose is found and the one in code is not |
| `tests/test_markdown_style.py::test_colons_are_counted_by_sentence_and_cell` | A sentence and a cell with two colons fail, and the exceptions do not count |
| `tests/test_markdown_style.py::test_sections_must_be_numbered_in_sequence` | A section without a number or out of order fails |
| `tests/test_markdown_style.py::test_selector_is_asked_of_readme_and_contributing_only` | The selector is asked only of `README` and `CONTRIBUTING` |
| `tests/test_markdown_style.py::test_footer_is_the_last_line` | The footer is the last line |
| `tests/test_markdown_style.py::test_a_sentence_over_two_lines_is_one` | A sentence broken in lines is counted as one |
| `tests/test_markdown_style.py::test_one_title_on_the_first_line` | A `#` off the first line, repeated or missing fails |
| `tests/test_markdown_style.py::test_the_documents_of_the_two_languages_have_one_shape` | `docs/pt-br` and `docs/en` have one shape |
| `tests/test_markdown_style.py::test_an_english_half_without_its_pair` | A `.en.md` without its pair fails |
| `tests/test_markdown_style.py::test_fences_need_a_language` | Only the opening fence needs the language |
| `tests/test_markdown_style.py::test_mirrored_pairs_report_a_missing_or_different_half` | A half is missing or the shape differs |
| `tests/test_markdown_style.py::test_a_readme_in_a_language_folder_has_no_twin` | A README in `docs/pt-br` needs no `.en.md`. |
| `tests/test_markdown_style.py::test_excluded_files_are_not_checked` | The globs of `exclude` leave the file out |
| `tests/test_markdown_style.py::test_an_unknown_rule_is_an_error` | An unknown rule is refused |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
