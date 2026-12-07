"""VHDL: the VSG with the rules of the project (`check-vhdl-style`)."""

from pathlib import Path

from riscv_tools import vhdl_style
from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, Finding, ToolSpec

LANGUAGE = "vhdl"


def _run(root: Path) -> list[Finding]:
    """Run the VSG over the files of the style guide.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    list of Finding
        The violations; empty when the VSG passes.
    """
    status, output = vhdl_style.run_vsg(root, False)
    if not status:
        return []
    return parsers.colon_lines(output) or parsers.raw_tail(output)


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
            parsers.colon_lines,
            call=lambda: _run(ctx.root),
        )
    ]
