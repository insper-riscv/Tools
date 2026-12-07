"""Markdown: the rules of the guide that `markdown_style` checks."""

from riscv_tools import markdown_style
from riscv_tools.guides.model import Context, Finding, ToolSpec
from riscv_tools.guides.parsers import colon_lines

LANGUAGE = "markdown"


def _run(ctx: Context) -> list[Finding]:
    """Check the Markdown files of the repository.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of Finding
        One finding for each problem.
    """
    settings = ctx.reference(LANGUAGE, "markdown.yaml")
    files = ctx.files.get(LANGUAGE, [])
    issues = markdown_style.check_markdown(ctx.root, files, settings)
    return [Finding(i.path, i.line, i.rule, i.message) for i in issues]


def specs(ctx: Context) -> list[ToolSpec]:
    """List the check of the Markdown guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        The `markdown-style` check, which runs in process.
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
