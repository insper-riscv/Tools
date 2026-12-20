"""Python: ruff, pycodestyle, pydocstyle, pylint e tipagem."""

import json
import os
import tomllib
from pathlib import Path, PurePosixPath
from typing import Any, cast

from riscv_tools.guides import parsers
from riscv_tools.guides.config import tool_tables
from riscv_tools.guides.files import excluded_globs
from riscv_tools.guides.mirror import glob_regex, mirror_without
from riscv_tools.guides.model import Context, Parser, ToolSpec

LANGUAGE = "python"


def _table(root: Path, *keys: str) -> dict[str, Any]:
    """Lê uma tabela do `pyproject.toml` do repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    *keys : str
        O caminho da tabela dentro de `[tool]`.

    Returns
    -------
    dict of str to Any
        A tabela; vazia quando não existe.
    """
    node: Any = tool_tables(root)
    for key in keys:
        if not isinstance(node, dict):
            return {}
        node = cast("dict[str, Any]", node).get(key, {})
    return cast("dict[str, Any]", node) if isinstance(node, dict) else {}


def _absolute(root: Path, values: object) -> list[str]:
    """Torna absoluta uma lista de caminhos do repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    values : object
        Uma lista de caminhos relativos; qualquer outra coisa dá uma
        lista vazia.

    Returns
    -------
    list of str
        Os caminhos dentro da raiz.
    """
    if not isinstance(values, list):
        return []
    return [str(root / str(item)) for item in cast("list[object]", values)]


def _toml_inline(value: Any) -> str:
    """Escreve um valor do Python como valor TOML em linha.

    Parameters
    ----------
    value : Any
        Um texto, uma lista ou um mapeamento deles.

    Returns
    -------
    str
        O texto TOML do valor.
    """
    if isinstance(value, dict):
        pairs = (
            f"{json.dumps(key)} = {_toml_inline(item)}"
            for key, item in cast("dict[str, Any]", value).items()
        )
        return "{" + ", ".join(pairs) + "}"
    if isinstance(value, list):
        items = cast("list[Any]", value)
        return "[" + ", ".join(_toml_inline(item) for item in items) + "]"
    return json.dumps(value)


def _ruff_options(ctx: Context) -> list[str]:
    """Monta as opções `--config` do Ruff.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of str
        Primeiro o arquivo de referência, depois o que o repositório
        acrescenta, que são os ignores por arquivo, as pastas de fontes
        e as exclusões.
    """
    options = ["--config", str(ctx.reference(LANGUAGE, "ruff.toml"))]
    extra = _table(ctx.root, "ruff")
    ignores = _table(ctx.root, "ruff", "lint").get("per-file-ignores")
    if isinstance(ignores, dict):
        text = f"lint.per-file-ignores={_toml_inline(ignores)}"
        options.extend(["--config", text])
    for key in ("exclude", "extend-exclude"):
        if key in extra:
            options.extend(["--config", f"{key}={_toml_inline(extra[key])}"])
    if "src" in extra:
        folders = _toml_inline(_absolute(ctx.root, extra["src"]))
        options.extend(["--config", f"src={folders}"])
    skipped = _table(ctx.root, "ruff", "format").get("exclude")
    if skipped is not None:
        text = f"format.exclude={_toml_inline(skipped)}"
        options.extend(["--config", text])
    return options


def _pyright_local(root: Path, local: dict[str, Any]) -> dict[str, Any]:
    """Lê o que o repositório soma ao Pyright, com caminhos absolutos.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    local : dict of str to Any
        A tabela `[tool.pyright]`.

    Returns
    -------
    dict of str to Any
        Os caminhos de busca, os stubs, as exclusões e o ambiente.
    """
    added: dict[str, Any] = {}
    for key in ("extraPaths", "exclude"):
        if key in local:
            added[key] = _absolute(root, cast("object", local[key]))
    for key in ("stubPath", "venvPath"):
        if key in local:
            added[key] = str(root / str(local[key]))
    if "venv" in local:
        added["venv"] = local["venv"]
    return added


def _pyright_config(ctx: Context) -> Path:
    """Escreve a configuração do Pyright da execução.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    Path
        Um `pyrightconfig.json` na pasta temporária, com a referência
        mais os arquivos e o que o repositório acrescenta (caminhos de
        busca e o ambiente), com caminhos absolutos.
    """
    config = cast(
        "dict[str, Any]",
        json.loads(ctx.reference(LANGUAGE, "pyrightconfig.json").read_text()),
    )
    config["include"] = [
        os.path.relpath(ctx.root / name, ctx.scratch) for name in _files(ctx)
    ]
    added = _pyright_local(ctx.root, _table(ctx.root, "pyright"))
    if "exclude" in added:
        added["exclude"] = [
            os.path.relpath(item, ctx.scratch) for item in added["exclude"]
        ]
    config.update(added)
    target = ctx.scratch / "pyrightconfig.json"
    target.write_text(json.dumps(config))
    return target


def _interpreter(root: Path) -> Path | None:
    """Acha o Python do ambiente que o repositório instala.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    Path or None
        O `bin/python` do ambiente que o `uv sync` criou, que é o de
        `UV_PROJECT_ENVIRONMENT` ou `VIRTUAL_ENV`, ou então o `.venv` do
        repositório; None quando não há nenhum.
    """
    named = [
        Path(os.environ[name])
        for name in ("UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV")
        if name in os.environ
    ]
    for folder in [*named, root / ".venv"]:
        python = folder / "bin" / "python"
        if python.is_file():
            return python
    return None


def _pyrefly_config(ctx: Context) -> Path:
    """Escreve a configuração do Pyrefly da execução.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    Path
        Um `pyrefly.toml` na pasta temporária, com a referência mais os
        caminhos de busca do repositório, absolutos, e o Python do
        ambiente que o repositório instala, que o Pyrefly não acharia a
        partir da pasta temporária.
    """
    text = ctx.reference(LANGUAGE, "pyrefly.toml").read_text()
    local = _table(ctx.root, "pyrefly")
    for key in ("search-path", "project-excludes"):
        if key in local:
            paths = _toml_inline(_absolute(ctx.root, local[key]))
            text += f"\n{key} = {paths}\n"
    python = _interpreter(ctx.root)
    if python is not None:
        text += f"\npython-interpreter-path = {_toml_inline(str(python))}\n"
    target = ctx.scratch / "pyrefly.toml"
    target.write_text(text)
    return target


def _strings(value: object) -> list[str]:
    """Dá como texto os itens de uma lista de uma tabela.

    Parameters
    ----------
    value : object
        Um valor lido do `pyproject.toml`.

    Returns
    -------
    list of str
        Os itens; vazia quando o valor não é uma lista.
    """
    if not isinstance(value, list):
        return []
    return [str(item) for item in cast("list[object]", value)]


def _matches(path: str, patterns: list[str]) -> bool:
    """Diz se um arquivo é nomeado por um dos caminhos ou globs.

    Parameters
    ----------
    path : str
        O arquivo, relativo à raiz.
    patterns : list of str
        Arquivos, pastas ou globs, relativos à raiz.

    Returns
    -------
    bool
        Verdadeiro quando um padrão é o arquivo, uma pasta dele ou um
        glob que o casa.
    """
    parts = PurePosixPath(path)
    return any(
        parts.full_match(pattern)
        or parts.is_relative_to(PurePosixPath(pattern))
        for pattern in patterns
    )


def _narrowed(ctx: Context, included: object, excluded: object) -> list[str]:
    """Aplica os caminhos da tabela de uma ferramenta aos Python.

    As ferramentas conferem os arquivos dados na linha de comando, diga
    a tabela o que disser, então o que o repositório declara é aplicado
    aqui.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    included : object
        Os caminhos a manter; todo arquivo quando a lista é vazia ou não
        existe.
    excluded : object
        Os caminhos a deixar de fora.

    Returns
    -------
    list of str
        Os arquivos que sobram.
    """
    keep = _strings(included)
    skip = _strings(excluded)
    return [
        path
        for path in _files(ctx)
        if (not keep or _matches(path, keep)) and not _matches(path, skip)
    ]


def _complexity(ctx: Context) -> list[str]:
    """Lê o limite de complexidade da referência.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of str
        A opção `--max-complexity-allowed` com o valor da referência.
    """
    path = ctx.reference(LANGUAGE, "complexipy.toml")
    limit = tomllib.loads(path.read_text())["max-complexity-allowed"]
    return ["--max-complexity-allowed", str(limit)]


def _files(ctx: Context) -> list[str]:
    """Dá os arquivos Python do repositório.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of str
        Os caminhos relativos à raiz.
    """
    return ctx.files.get(LANGUAGE, [])


def _pylint_inputs(ctx: Context) -> tuple[list[str], list[str]]:
    """Dá as opções e os arquivos da execução do Pylint.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    tuple of list of str and list of str
        A opção `--source-roots` que o repositório acrescenta e os
        arquivos a conferir, que são os que não têm nenhuma parte do
        caminho no `ignore` de `[tool.pylint.main]`. O Pylint só o
        aplica quando percorre uma pasta, não a um arquivo nomeado na
        linha de comando.
    """
    table = _table(ctx.root, "pylint", "main")
    ignored = {
        str(item) for item in cast("list[object]", table.get("ignore", []))
    }
    roots = _absolute(ctx.root, table.get("source-roots", []))
    options = [f"--source-roots={','.join(roots)}"] if roots else []
    files = [
        path for path in _files(ctx) if ignored.isdisjoint(Path(path).parts)
    ]
    return options, files


def _runner(ctx: Context) -> list[str]:
    """Dá o prefixo das ferramentas que precisam do ambiente do projeto.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of str
        `uv run` quando o repositório tem arquivo de lock, senão nada.
    """
    return ["uv", "run"] if (ctx.root / "uv.lock").is_file() else []


def _spec(
    ctx: Context,
    name: str,
    command: list[str],
    parse: Parser,
    **options: Any,
) -> ToolSpec:
    """Monta o spec de uma ferramenta com os argumentos do `paths.yaml`.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    name : str
        O nome da ferramenta no relatório.
    command : list of str
        A linha de comando.
    parse : Parser
        O leitor da saída.
    **options : Any
        O `fix` e o `network` do spec.

    Returns
    -------
    ToolSpec
        O spec; `binary` é o executável que o comando chama.
    """
    full = [*command, *ctx.arguments(name)]
    if options.get("fix"):
        options["fix"] = [*options["fix"], *ctx.arguments(name)]
    return ToolSpec(name, LANGUAGE, full[0], full, parse, **options)


_NEEDS = {
    "deptry": "pyproject.toml",
    "codeclone": "codeclone.baseline.json",
    "uv-audit": "uv.lock",
}


def _applies(ctx: Context, name: str) -> bool:
    """Diz se uma ferramenta tem no repositório o que precisa.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.
    name : str
        O nome da ferramenta.

    Returns
    -------
    bool
        Falso para uma ferramenta que lê um arquivo que o repositório
        não tem, como o manifesto do `deptry`, a baseline do `codeclone`
        e o arquivo de lock do `uv audit`.
    """
    needed = _NEEDS.get(name)
    return needed is None or (ctx.root / needed).is_file()


def _semgrep_excludes(ctx: Context) -> list[str]:
    """Dá ao `semgrep` os globs que os guias deixam de fora.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of str
        Um `--exclude` para cada glob de `tree.guides.exclude`.
    """
    return [f"--exclude={glob}" for glob in excluded_globs(ctx.root)]


def _deptry_excludes(ctx: Context) -> list[str]:
    """Dá ao `deptry` os globs que os guias deixam de fora.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of str
        Opções `--extend-exclude`, com as de `[tool.deptry]`, que a
        linha de comando substituiria, e uma para cada glob de
        `tree.guides.exclude`. Vazia quando não há glob.
    """
    globs = excluded_globs(ctx.root)
    if not globs:
        return []
    own = _strings(_table(ctx.root, "deptry").get("extend_exclude"))
    patterns = [*own, *(glob_regex(glob) for glob in globs)]
    return [f"--extend-exclude={pattern}" for pattern in patterns]


def _codeclone(ctx: Context) -> ToolSpec:
    """Monta a verificação de código duplicado.

    O `codeclone` não tem opção que exclua um caminho, então quando o
    `tree.guides.exclude` nomeia arquivos Python ele roda sobre uma
    cópia do repositório sem eles.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    ToolSpec
        A verificação do `codeclone`.
    """
    mirror = mirror_without(ctx)
    if mirror is None:
        command = ["codeclone", ".", "--fail-on-new"]
        return _spec(ctx, "codeclone", command, parsers.colon_lines)
    baseline = f"--baseline={mirror / 'codeclone.baseline.json'}"
    command = ["codeclone", str(mirror), "--fail-on-new", baseline]
    return _spec(
        ctx,
        "codeclone",
        command,
        lambda text: parsers.colon_lines(text.replace(f"{mirror}/", "")),
    )


def specs(ctx: Context) -> list[ToolSpec]:
    """Lista as ferramentas do guia de Python.

    Parameters
    ----------
    ctx : Context
        O repositório e a pasta dos guias.

    Returns
    -------
    list of ToolSpec
        As verificações, na ordem em que o relatório as lista.
    """
    files = _files(ctx)
    ref = ctx.reference
    run = _runner(ctx)
    ruff = _ruff_options(ctx)
    pylint_options, pylint_files = _pylint_inputs(ctx)
    pyrefly = _table(ctx.root, "pyrefly")
    pyrefly_files = _narrowed(
        ctx,
        pyrefly.get("project-includes"),
        pyrefly.get("project-excludes"),
    )
    complexipy = _table(ctx.root, "complexipy")
    complexipy_files = _narrowed(
        ctx, complexipy.get("paths"), complexipy.get("exclude")
    )
    built = [
        _spec(
            ctx,
            "ruff",
            [
                "ruff",
                "check",
                *ruff,
                "--force-exclude",
                "--output-format=json",
                *files,
            ],
            parsers.ruff_json,
        ),
        _spec(
            ctx,
            "ruff-format",
            ["ruff", "format", "--check", *ruff, "--force-exclude", *files],
            parsers.arrow_lines,
            fix=["ruff", "format", *ruff, "--force-exclude", *files],
        ),
        _spec(
            ctx,
            "pycodestyle",
            [
                "pycodestyle",
                f"--config={ref(LANGUAGE, 'pycodestyle.cfg')}",
                *files,
            ],
            parsers.colon_lines,
        ),
        _spec(
            ctx,
            "pydocstyle",
            ["pydocstyle", f"--config={ref(LANGUAGE, '.pydocstyle')}", *files],
            parsers.pydocstyle_lines,
        ),
        _spec(
            ctx,
            "pylint",
            [
                *run,
                "pylint",
                f"--rcfile={ref(LANGUAGE, 'pylint.toml')}",
                "--msg-template={path}:{line}: {msg_id} {msg}",
                *pylint_options,
                *pylint_files,
            ],
            parsers.colon_lines,
        ),
        _spec(
            ctx,
            "pyright",
            [*run, "pyright", "--outputjson", "-p", str(_pyright_config(ctx))],
            parsers.pyright_json,
        ),
        _spec(
            ctx,
            "pyrefly",
            [
                "pyrefly",
                "check",
                "--config",
                str(_pyrefly_config(ctx)),
                "--output-format",
                "min-text",
                *pyrefly_files,
            ],
            parsers.pyrefly_lines,
        ),
        _spec(
            ctx,
            "deptry",
            [*run, "deptry", ".", *_deptry_excludes(ctx)],
            parsers.colon_lines,
        ),
        _spec(
            ctx,
            "complexipy",
            [
                "complexipy",
                *_complexity(ctx),
                "--failed",
                "--plain",
                *complexipy_files,
            ],
            parsers.colon_lines,
        ),
        _codeclone(ctx),
        _spec(
            ctx,
            "semgrep",
            [
                "semgrep",
                "scan",
                "--config",
                "p/python",
                "--error",
                "--emacs",
                *_semgrep_excludes(ctx),
                ".",
            ],
            parsers.colon_lines,
            network=True,
        ),
        _spec(
            ctx, "uv-audit", ["uv", "audit"], parsers.colon_lines, network=True
        ),
    ]
    # Sem arquivo, a ferramenta conferiria outra coisa ou recusaria.
    empty = {
        name
        for name, chosen in (
            ("pylint", pylint_files),
            ("pyrefly", pyrefly_files),
            ("complexipy", complexipy_files),
        )
        if not chosen
    }
    return [
        spec
        for spec in built
        if spec.name not in empty and _applies(ctx, spec.name)
    ]
