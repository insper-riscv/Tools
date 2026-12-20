"""O contexto de build da imagem deixa de fora segredos e testes."""

from pathlib import Path

from support import check_in

ROOT = Path(__file__).resolve().parent.parent


def test_the_build_context_has_no_env_file_and_no_test() -> None:
    """O `.dockerignore` segue o guia de Dockerfile."""
    ignored = (ROOT / ".dockerignore").read_text().splitlines()
    for pattern in ("**/.env*", "tests"):
        check_in(pattern, ignored)
