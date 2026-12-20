"""Bash: shellcheck, shfmt e as regras que só o guia descreve."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import cast

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, Finding, ToolSpec
from riscv_tools.process import QUICK, run_tool

LANGUAGE = "bash"
MAX_LINES = 100
MAX_COLUMNS = 80
SHEBANG = "#!/bin/bash"
_TESTS = ("[", "test")
_FLAGS = {
    "switch_case_indent": "-ci",
    "binary_next_line": "-bn",
}


def shfmt_flags(editorconfig: Path) -> list[str]:
    """Passa o `.editorconfig` do guia para opções do `shfmt`.

    Parameters
    ----------
    editorconfig : Path
        O `.editorconfig` de referência.

    Returns
    -------
    list of str
        As opções, que são o recuo, a variante do shell e as duas chaves
        que estiverem ligadas.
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
    """Procura os scripts que passam do limite depois do `shfmt`.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    flags : list of str
        As opções do `shfmt`.

    Returns
    -------
    list of Finding
        Um achado para cada script acima do limite.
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


def _test_name(table: dict[str, object]) -> str:
    """Dá o comando de um nó que é uma chamada a `[` ou a `test`.

    Parameters
    ----------
    table : dict of str to object
        Um nó do JSON de `shfmt --to-json`.

    Returns
    -------
    str
        `[` ou `test`; vazio para qualquer outro nó.
    """
    if table.get("Type") != "CallExpr" or not table.get("Args"):
        return ""
    words = cast("list[dict[str, list[dict[str, str]]]]", table["Args"])
    parts = words[0]["Parts"]
    name = parts[0].get("Value", "")
    return name if len(parts) == 1 and name in _TESTS else ""


def _test_commands(node: object) -> Iterator[tuple[int, str]]:
    """Percorre a árvore do `shfmt` atrás de chamadas a `[` e a `test`.

    Parameters
    ----------
    node : object
        Um nó do JSON de `shfmt --to-json`.

    Yields
    ------
    tuple of int and str
        A linha e o comando de cada chamada.
    """
    if isinstance(node, list):
        for item in cast("list[object]", node):
            yield from _test_commands(item)
    if not isinstance(node, dict):
        return
    table = cast("dict[str, object]", node)
    name = _test_name(table)
    if name:
        yield cast("dict[str, int]", table["Pos"])["Line"], name
    for value in table.values():
        yield from _test_commands(value)


def _single_brackets(ctx: Context, path: str, text: str) -> list[Finding]:
    """Acha os testes escritos com `[ ]` ou `test` num script.

    O script é analisado pelo `shfmt`, de modo que um colchete dentro de
    comentário, texto ou here-document não conta.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    path : str
        O script, relativo à raiz.
    text : str
        O conteúdo dele.

    Returns
    -------
    list of Finding
        Um achado para cada teste, ou um achado `parse` quando o script
        não pôde ser analisado.
    """
    done = run_tool(
        ["shfmt", "-ln", "bash", "--to-json"],
        cwd=ctx.root,
        input=text,
        capture_output=True,
        text=True,
        check=False,
        timeout=QUICK,
    )
    try:
        tree = json.loads("" if done.returncode else done.stdout)
    except json.JSONDecodeError:
        message = "shfmt could not parse the script"
        return [Finding(path, 0, "parse", message)]
    return [
        Finding(path, line, "double-bracket", f"use [[ ]] instead of {name}")
        for line, name in _test_commands(tree)
    ]


def _layout(path: str, text: str) -> list[Finding]:
    """Confere a primeira linha e a largura das linhas de um script.

    Parameters
    ----------
    path : str
        O script, relativo à raiz.
    text : str
        O conteúdo dele.

    Returns
    -------
    list of Finding
        Os achados `shebang` e `line-length`.
    """
    lines = text.split("\n")
    found: list[Finding] = []
    if lines[0] != SHEBANG:
        message = f"the first line must be {SHEBANG}"
        found.append(Finding(path, 1, "shebang", message))
    found.extend(
        Finding(
            path,
            number,
            "line-length",
            f"{len(line)} columns, the limit is {MAX_COLUMNS}",
        )
        for number, line in enumerate(lines, 1)
        if len(line) > MAX_COLUMNS
    )
    return found


def _style(ctx: Context) -> list[Finding]:
    """Confere o que o guia pede e nenhuma das ferramentas olha.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of Finding
        Os achados de primeira linha, largura e testes de todo script.
    """
    found: list[Finding] = []
    for path in ctx.files.get(LANGUAGE, []):
        text = (ctx.root / path).read_text(encoding="utf-8", errors="replace")
        found.extend(_layout(path, text))
        found.extend(_single_brackets(ctx, path, text))
    return found


def specs(ctx: Context) -> list[ToolSpec]:
    """Lista as ferramentas do guia de Bash.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        As verificações do `shellcheck`, do `shfmt`, do tamanho e das
        regras de estilo do guia.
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
        ToolSpec(
            "bash-style",
            LANGUAGE,
            "shfmt",
            ["shfmt"],
            parsers.colon_lines,
            call=lambda: _style(ctx),
        ),
    ]
