"""Dockerfile: hadolint com a configuração do guia."""

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, ToolSpec

LANGUAGE = "dockerfile"


def specs(ctx: Context) -> list[ToolSpec]:
    """Lista a ferramenta do guia de Dockerfile.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        O `hadolint` sobre todo Dockerfile.
    """
    config = ctx.reference(LANGUAGE, ".hadolint.yaml")
    command = ["hadolint", "--config", str(config), "--no-color"]
    files = ctx.files.get(LANGUAGE, [])
    return [
        ToolSpec(
            "hadolint",
            LANGUAGE,
            "hadolint",
            [*command, *ctx.arguments("hadolint"), *files],
            parsers.hadolint_lines,
        )
    ]
