"""Rust: rustfmt, clippy, cargo audit and cargo deny."""

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, ToolSpec
from riscv_tools.repo_walk import list_files

LANGUAGE = "rust"


def _loose(ctx: Context, config: str) -> list[ToolSpec]:
    """Check the format of Rust files that belong to no crate.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.
    config : str
        The `--config-path` option of the reference.

    Returns
    -------
    list of ToolSpec
        `rustfmt` over the files; `cargo` needs a manifest.
    """
    command = ["rustfmt", config, *ctx.arguments("rustfmt")]
    files = ctx.files.get(LANGUAGE, [])
    return [
        ToolSpec(
            "rustfmt",
            LANGUAGE,
            "rustfmt",
            [*command, "--check", *files],
            parsers.cargo_diff_lines,
            fix=[*command, *files],
        )
    ]


def specs(ctx: Context) -> list[ToolSpec]:
    """List the tools of the Rust guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        The checks, run from the root of the repository; only `rustfmt`
        when the repository has no `Cargo.toml` at all. A manifest
        below the root keeps the `cargo` checks, which then fail.
    """
    folder = ctx.reference(LANGUAGE, "rustfmt.toml").parent
    config = f"--config-path={folder}"
    if next(list_files(ctx.root, "Cargo.toml"), None) is None:
        return _loose(ctx, config)
    extra = ctx.arguments
    return [
        ToolSpec(
            "cargo-fmt",
            LANGUAGE,
            "cargo",
            ["cargo", "fmt", "--check", "--", config, *extra("cargo-fmt")],
            parsers.cargo_diff_lines,
            fix=["cargo", "fmt", "--", config, *extra("cargo-fmt")],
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
                *extra("cargo-clippy"),
            ],
            parsers.colon_lines,
            env={"CLIPPY_CONF_DIR": str(folder)},
        ),
        ToolSpec(
            "cargo-audit",
            LANGUAGE,
            "cargo-audit",
            ["cargo", "audit", *extra("cargo-audit")],
            parsers.raw_tail,
            network=True,
        ),
        ToolSpec(
            "cargo-deny",
            LANGUAGE,
            "cargo-deny",
            ["cargo", "deny", "check", *extra("cargo-deny")],
            parsers.colon_lines,
            network=True,
        ),
    ]
