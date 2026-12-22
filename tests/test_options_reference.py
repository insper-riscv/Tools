"""A referência de opções confere com o leitor de argumentos."""

import os
from pathlib import Path

import pytest
from options_reference_support import render
from support import check_equal

_DOCS = Path(__file__).resolve().parent.parent / "docs"
_HINT = "regenere com UPDATE_OPTIONS_REFERENCE=1 uv run pytest"


@pytest.mark.parametrize("lang", ["pt-br", "en"])
def test_options_reference_is_current(lang: str) -> None:
    """O documento versionado é o gerado; a variável o reescreve."""
    path = _DOCS / lang / "command-options.md"
    text = render(lang)
    if os.environ.get("UPDATE_OPTIONS_REFERENCE") == "1":
        path.write_text(text, encoding="utf-8")
    check_equal(path.read_text(encoding="utf-8"), text, _HINT)
