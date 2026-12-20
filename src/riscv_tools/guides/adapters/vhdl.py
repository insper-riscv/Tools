"""VHDL: o VSG com as regras do projeto (`check-vhdl-style`)."""

from riscv_tools import vhdl_style
from riscv_tools.guides import parsers
from riscv_tools.guides.config import vsg_reference
from riscv_tools.guides.model import Context, Finding, ToolSpec

LANGUAGE = "vhdl"


def _run(ctx: Context) -> list[Finding]:
    """Roda o VSG sobre todo arquivo VHDL que os guias cobrem.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of Finding
        As violações dos arquivos que os guias cobrem; vazia quando o
        VSG passa.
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
    """Lista a verificação do guia de VHDL.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        A verificação `vsg`, que chama o `check-vhdl-style` dentro do
        processo.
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
