"""VHDL: the VSG with the rules of the project (`check-vhdl-style`)."""

from riscv_tools import vhdl_style
from riscv_tools.guides import parsers
from riscv_tools.guides.config import vsg_reference
from riscv_tools.guides.model import Context, Finding, ToolSpec

LANGUAGE = "vhdl"


def _run(ctx: Context) -> list[Finding]:
    """Run the VSG over every VHDL file the guides cover.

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
    selection = vhdl_style.Selection(
        files=ctx.files.get(LANGUAGE, []),
        config=vsg_reference(ctx.guides, "vsg.yaml"),
        board_config=vsg_reference(ctx.guides, "vsg-board.yaml"),
        arguments=ctx.arguments("vsg"),
    )
    status, output = vhdl_style.run_vsg(
        ctx.root, False, "syntastic", selection
    )
    if not status:
        return []
    return parsers.vsg_lines(output) or parsers.raw_tail(output)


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
