"""VHDL: the VSG with the rules of the project (`check-vhdl-style`)."""

from riscv_tools import vhdl_style
from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, Finding, ToolSpec

LANGUAGE = "vhdl"


def _run(ctx: Context) -> list[Finding]:
    """Run the VSG over the files of the style guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of Finding
        The violations of the files the guides cover; empty when the
        VSG passes.
    """
    status, output = vhdl_style.run_vsg(ctx.root, False, "syntastic")
    if not status:
        return []
    found = parsers.vsg_lines(output)
    if not found:
        return parsers.raw_tail(output)
    covered = set(ctx.files.get(LANGUAGE, []))
    return [f for f in found if f.path in covered]


def specs(ctx: Context) -> list[ToolSpec]:
    """List the check of the VHDL guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        The `vsg` check, which calls `check-vhdl-style` in process.
    """
    return [
        ToolSpec(
            "vsg",
            LANGUAGE,
            "",
            ["check-vhdl-style"],
            parsers.vsg_lines,
            call=lambda: _run(ctx),
        )
    ]
