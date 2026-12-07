"""Dockerfile: hadolint with the configuration of the guide."""

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, ToolSpec

LANGUAGE = "dockerfile"


def specs(ctx: Context) -> list[ToolSpec]:
    """List the tool of the Dockerfile guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        `hadolint` over every Dockerfile.
    """
    config = ctx.reference(LANGUAGE, ".hadolint.yaml")
    command = ["hadolint", "--config", str(config), "--no-color"]
    files = ctx.files.get(LANGUAGE, [])
    return [
        ToolSpec(
            "hadolint",
            LANGUAGE,
            "hadolint",
            [*command, *ctx.extra.get("hadolint", []), *files],
            parsers.hadolint_lines,
        )
    ]
