"""C and C++: clang-format and clang-tidy, as the guides ask."""

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, ToolSpec

LANGUAGE = "c-cpp"


def _tidy(
    ctx: Context, name: str, suffix: tuple[str, ...], standard: str
) -> list[ToolSpec]:
    """Build the clang-tidy spec of the files of one language.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.
    name : str
        The name of the check in the report.
    suffix : tuple of str
        The file endings the check covers.
    standard : str
        The `-std` option of the compiler.

    Returns
    -------
    list of ToolSpec
        The spec, or an empty list when no file has the endings.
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
    """List the tools of the C and C++ guides.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        `clang-format` for every file, and `clang-tidy` for the sources
        of each language (headers are read through the sources).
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
