"""Rust: rustfmt, clippy, cargo audit e cargo deny."""

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, ToolSpec
from riscv_tools.repo_walk import list_files

LANGUAGE = "rust"


def _loose(ctx: Context, config: str) -> list[ToolSpec]:
    """Confere o formato de arquivos Rust que não são de nenhum crate.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    config : str
        A opção `--config-path` da referência.

    Returns
    -------
    list of ToolSpec
        O `rustfmt` sobre os arquivos, pois o `cargo` precisa de um
        manifesto.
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
    """Lista as ferramentas do guia de Rust.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        As verificações, rodadas na raiz do repositório; só o `rustfmt`
        quando o repositório não tem nenhum `Cargo.toml`. Um manifesto
        abaixo da raiz mantém as verificações do `cargo`, que então
        falham.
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
