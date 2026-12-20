"""Bash: shellcheck, shfmt and the length limit of a script."""

from pathlib import Path

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, Finding, ToolSpec
from riscv_tools.process import QUICK, run_tool

LANGUAGE = "bash"
MAX_LINES = 100
_FLAGS = {
    "switch_case_indent": "-ci",
    "binary_next_line": "-bn",
}


def shfmt_flags(editorconfig: Path) -> list[str]:
    """Turn the `.editorconfig` of the guide into options of `shfmt`.

    Parameters
    ----------
    editorconfig : Path
        The reference `.editorconfig`.

    Returns
    -------
    list of str
        The options: the indent, the variant of the shell and the two
        switches that are on.
    """
    values: dict[str, str] = {}
    for raw in editorconfig.read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if "=" in line and not line.startswith("["):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    flags = ["-i", values.get("indent_size", "2")]
    if "shell_variant" in values:
        flags.extend(["-ln", values["shell_variant"]])
    flags.extend(
        option for key, option in _FLAGS.items() if values.get(key) == "true"
    )
    return flags


def _too_long(ctx: Context, flags: list[str]) -> list[Finding]:
    """Find the scripts longer than the limit after `shfmt`.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.
    flags : list of str
        The options of `shfmt`.

    Returns
    -------
    list of Finding
        One finding for each script above the limit.
    """
    found: list[Finding] = []
    for path in ctx.files.get(LANGUAGE, []):
        done = run_tool(
            ["shfmt", *flags, path],
            cwd=ctx.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=QUICK,
        )
        lines = len(done.stdout.splitlines())
        if lines > MAX_LINES:
            found.append(
                Finding(
                    path,
                    0,
                    "length",
                    f"{lines} lines after shfmt, the limit is {MAX_LINES}",
                )
            )
    return found


def specs(ctx: Context) -> list[ToolSpec]:
    """List the tools of the Bash guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        The checks of `shellcheck`, `shfmt` and the script length.
    """
    files = ctx.files.get(LANGUAGE, [])
    rc = ctx.reference(LANGUAGE, ".shellcheckrc")
    flags = [
        *shfmt_flags(ctx.reference(LANGUAGE, ".editorconfig")),
        *ctx.arguments("shfmt"),
    ]
    checks = ["--format=gcc", *ctx.arguments("shellcheck")]
    return [
        ToolSpec(
            "shellcheck",
            LANGUAGE,
            "shellcheck",
            ["shellcheck", f"--rcfile={rc}", *checks, *files],
            parsers.colon_lines,
        ),
        ToolSpec(
            "shfmt",
            LANGUAGE,
            "shfmt",
            ["shfmt", *flags, "-l", *files],
            parsers.listed_files("not formatted by shfmt", "format"),
            fix=["shfmt", *flags, "-w", *files],
            lists=True,
        ),
        ToolSpec(
            "bash-length",
            LANGUAGE,
            "shfmt",
            ["shfmt"],
            parsers.colon_lines,
            call=lambda: _too_long(ctx, flags),
        ),
    ]
