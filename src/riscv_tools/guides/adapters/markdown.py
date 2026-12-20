"""Markdown: as regras do guia que o `markdown_style` confere."""

from riscv_tools import markdown_style
from riscv_tools.guides.model import Context, Finding, ToolSpec
from riscv_tools.guides.parsers import colon_lines

LANGUAGE = "markdown"


def _run(ctx: Context) -> list[Finding]:
    """Confere os arquivos Markdown do repositório.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of Finding
        Um achado para cada problema.
    """
    settings = ctx.reference(LANGUAGE, "markdown.yaml")
    files = ctx.files.get(LANGUAGE, [])
    issues = markdown_style.check_markdown(ctx.root, files, settings)
    return [Finding(i.path, i.line, i.rule, i.message) for i in issues]


def specs(ctx: Context) -> list[ToolSpec]:
    """Lista a verificação do guia de Markdown.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        A verificação `markdown-style`, que roda dentro do processo.
    """
    return [
        ToolSpec(
            "markdown-style",
            LANGUAGE,
            "",
            ["markdown-style"],
            colon_lines,
            call=lambda: _run(ctx),
        )
    ]
