"""C e C++: clang-format e clang-tidy, como os guias pedem."""

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, ToolSpec

LANGUAGE = "c-cpp"


def _tidy(
    ctx: Context, name: str, suffix: tuple[str, ...], standard: str
) -> list[ToolSpec]:
    """Monta o spec do clang-tidy para os arquivos de uma linguagem.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    name : str
        O nome da verificação no relatório.
    suffix : tuple of str
        As terminações de arquivo que a verificação cobre.
    standard : str
        A opção `-std` do compilador.

    Returns
    -------
    list of ToolSpec
        O spec, ou uma lista vazia quando nenhum arquivo tem as
        terminações.
    """
    files = [f for f in ctx.files.get(LANGUAGE, []) if f.endswith(suffix)]
    if not files:
        return []
    config = ctx.reference(LANGUAGE, ".clang-tidy")
    command = [
        "clang-tidy",
        f"--config-file={config}",
        "--warnings-as-errors=*",
        "--quiet",
        *files,
        "--",
        standard,
    ]
    return [
        ToolSpec(
            name,
            LANGUAGE,
            "clang-tidy",
            [*command, *ctx.arguments(name)],
            parsers.colon_lines,
        )
    ]


def specs(ctx: Context) -> list[ToolSpec]:
    """Lista as ferramentas dos guias de C e C++.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        O `clang-format` para todo arquivo e o `clang-tidy` para os
        fontes de cada linguagem (os cabeçalhos são lidos por eles).
    """
    files = ctx.files.get(LANGUAGE, [])
    style = f"--style=file:{ctx.reference(LANGUAGE, '.clang-format')}"
    extra = ctx.arguments("clang-format")
    format_spec = ToolSpec(
        "clang-format",
        LANGUAGE,
        "clang-format",
        ["clang-format", style, *extra, "--dry-run", "--Werror", *files],
        parsers.colon_lines,
        fix=["clang-format", style, *extra, "-i", *files],
    )
    return [
        format_spec,
        *_tidy(ctx, "clang-tidy", (".c",), "-std=gnu23"),
        *_tidy(ctx, "clang-tidy-cpp", (".cpp", ".cc"), "-std=gnu++23"),
    ]
