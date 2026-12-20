"""Os leitores da saída de cada ferramenta dos guias."""

import json

from support import check_equal

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Finding


def test_colon_lines_reads_codes_in_front_and_behind() -> None:
    """O código é lido antes ou depois do texto da linha."""
    text = (
        "a.py:2:1: E302 expected 2 blank lines, found 0\n"
        "b.c:7:3: error: bad name [readability-identifier-naming]\n"
        "x.sh:4:1: note: Double quote [SC2086]\n"
        "not a finding\n"
    )
    check_equal(
        parsers.colon_lines(text),
        [
            Finding("a.py", 2, "E302", "expected 2 blank lines, found 0"),
            Finding("b.c", 7, "readability-identifier-naming", "bad name"),
            Finding("x.sh", 4, "SC2086", "Double quote"),
        ],
    )


def test_ruff_json_reads_the_diagnostics() -> None:
    """O JSON do `ruff check` dá arquivo, linha, código e texto."""
    data = [
        {
            "code": "I001",
            "filename": "/w/a.py",
            "location": {"row": 1, "column": 1},
            "message": "Import block is un-sorted",
        }
    ]
    check_equal(
        parsers.ruff_json(json.dumps(data)),
        [Finding("/w/a.py", 1, "I001", "Import block is un-sorted")],
    )
    check_equal(parsers.ruff_json("not json"), [])


def test_pyright_json_keeps_errors_and_warnings() -> None:
    """As linhas do pyright contam de 1 e a informação fica de fora."""
    data = {
        "generalDiagnostics": [
            {
                "file": "/w/a.py",
                "severity": "error",
                "message": "Import is not accessed",
                "range": {"start": {"line": 0}},
                "rule": "reportUnusedImport",
            },
            {
                "file": "/w/a.py",
                "severity": "information",
                "message": "fyi",
                "range": {"start": {"line": 3}},
            },
        ]
    }
    check_equal(
        parsers.pyright_json(json.dumps(data)),
        [
            Finding(
                "/w/a.py", 1, "reportUnusedImport", "Import is not accessed"
            )
        ],
    )


def test_pyrefly_lines_reads_the_min_text_format() -> None:
    """Cada linha `ERROR path:line:col-col: text [code]` é um achado."""
    text = (
        "ERROR a.py:2:7-8: `f` is missing an annotation [implicit-any]\n"
        " INFO 1 error\n"
    )
    check_equal(
        parsers.pyrefly_lines(text),
        [Finding("a.py", 2, "implicit-any", "`f` is missing an annotation")],
    )


def test_pydocstyle_lines_pairs_the_head_with_the_code() -> None:
    """As duas linhas de uma entrada viram um só achado."""
    text = (
        "a.py:1 at module level:\n"
        "        D100: Missing docstring in public module\n"
        "a.py:2 in public function `f`:\n"
        "        D103: Missing docstring in public function\n"
    )
    check_equal(
        parsers.pydocstyle_lines(text),
        [
            Finding("a.py", 1, "D100", "Missing docstring in public module"),
            Finding("a.py", 2, "D103", "Missing docstring in public function"),
        ],
    )


def test_arrow_lines_reads_the_ruff_formatter() -> None:
    """O local `--> path:line` do `ruff format --check` é lido."""
    text = "unformatted: File would be reformatted\n --> a.py:2:1\n"
    check_equal(
        parsers.arrow_lines(text),
        [Finding("a.py", 2, "format", "would be reformatted")],
    )


def test_listed_files_skips_the_lines_without_the_prefix() -> None:
    """Só as linhas que começam pelo prefixo nomeiam um arquivo."""
    read = parsers.listed_files("not formatted", "format", "Changed ")
    check_equal(
        read("Changed lib/a.dart\nFormatted 3 files (1 changed)\n"),
        [Finding("lib/a.dart", 0, "format", "not formatted")],
    )
    plain = parsers.listed_files("not formatted", "format")
    check_equal(plain("a.sh\n\nb.sh\n")[1].path, "b.sh")


def test_dart_analyze_lines_reads_the_diagnostics() -> None:
    """A linha `severity - path:line:col - text - code` é um achado."""
    text = "  info - lib/a.dart:3:5 - Unused import - unused_import\n"
    check_equal(
        parsers.dart_analyze_lines(text),
        [Finding("lib/a.dart", 3, "unused_import", "Unused import")],
    )


def test_hadolint_lines_reads_the_default_format() -> None:
    """A linha `path:line CODE level: text` é um achado."""
    text = "Dockerfile:3 DL3059 info: Multiple consecutive `RUN`\n"
    check_equal(
        parsers.hadolint_lines(text),
        [Finding("Dockerfile", 3, "DL3059", "Multiple consecutive `RUN`")],
    )


def test_cargo_diff_lines_reads_the_hunks() -> None:
    """Cada cabeçalho `Diff in path:line:` é um achado."""
    check_equal(
        parsers.cargo_diff_lines("Diff in src/main.rs:4:\n-x\n+y\n"),
        [Finding("src/main.rs", 4, "format", "would be reformatted")],
    )


def test_raw_tail_keeps_the_last_lines() -> None:
    """O que ninguém entende fica, como as cinco últimas linhas."""
    text = "\n".join(f"line {n}" for n in range(8))
    found = parsers.raw_tail(text)
    check_equal(len(found), 1)
    check_equal(found[0].message, "line 3 | line 4 | line 5 | line 6 | line 7")
    check_equal(parsers.raw_tail("")[0].message, "failed without output")
