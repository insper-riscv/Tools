"""Rust: rustfmt, clippy, cargo audit and cargo deny."""

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, ToolSpec

LANGUAGE = "rust"


def specs(ctx: Context) -> list[ToolSpec]:
    """List the tools of the Rust guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        The checks, run from the root of the repository.
    """
    folder = ctx.reference(LANGUAGE, "rustfmt.toml").parent
    config = f"--config-path={folder}"
    return [
        ToolSpec(
            "cargo-fmt",
            LANGUAGE,
            "cargo",
            ["cargo", "fmt", "--check", "--", config],
            parsers.cargo_diff_lines,
            fix=["cargo", "fmt", "--", config],
        ),
        ToolSpec(
            "cargo-clippy",
            LANGUAGE,
            "cargo",
            [
                "cargo",
                "clippy",
                "--all-targets",
                "--message-format=short",
                "--",
                "-D",
                "warnings",
            ],
            parsers.colon_lines,
            env={"CLIPPY_CONF_DIR": str(folder)},
        ),
        ToolSpec(
            "cargo-audit",
            LANGUAGE,
            "cargo-audit",
            ["cargo", "audit"],
            parsers.raw_tail,
            network=True,
        ),
        ToolSpec(
            "cargo-deny",
            LANGUAGE,
            "cargo-deny",
            ["cargo", "deny", "check"],
            parsers.colon_lines,
            network=True,
        ),
    ]
