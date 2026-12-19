"""Python: ruff, pycodestyle, pydocstyle, pylint, the type checkers."""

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
    """Read a table of the `pyproject.toml` of the repository.

    Parameters
    ----------
    root : Path
        The repository root.
    *keys : str
        The path of the table under `[tool]`.

    Returns
    -------
    dict of str to Any
        The table; empty when it is absent.
    """
    node: Any = tool_tables(root)
    for key in keys:
        if not isinstance(node, dict):
            return {}
        node = cast("dict[str, Any]", node).get(key, {})
    return cast("dict[str, Any]", node) if isinstance(node, dict) else {}


def _absolute(root: Path, values: object) -> list[str]:
    """Make a list of paths of the repository absolute.

    Parameters
    ----------
    root : Path
        The repository root.
    values : object
        A list of relative paths; anything else gives an empty list.

    Returns
    -------
    list of str
        The paths under the root.
    """
    if not isinstance(values, list):
        return []
    return [str(root / str(item)) for item in cast("list[object]", values)]


def _toml_inline(value: Any) -> str:
    """Write a Python value as a TOML inline value.

    Parameters
    ----------
    value : Any
        A string, a list or a mapping of them.

    Returns
    -------
    str
        The TOML text of the value.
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
    """Build the `--config` options of Ruff.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of str
        The reference file first, then what the repository adds: the
        per-file ignores, the source folders and the exclusions.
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
    """Read what the repository adds to Pyright, with absolute paths.

    Parameters
    ----------
    root : Path
        The repository root.
    local : dict of str to Any
        The `[tool.pyright]` table.

    Returns
    -------
    dict of str to Any
        The search paths, the stubs, the exclusions and the environment.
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
    """Write the Pyright configuration of the run.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    Path
        A `pyrightconfig.json` in the scratch folder: the reference
        plus the files and what the repository adds (search paths and
        the environment), with absolute paths.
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
    """Find the Python of the environment the repository installs.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    Path or None
        The `bin/python` of the environment `uv sync` built: the one in
        `UV_PROJECT_ENVIRONMENT` or `VIRTUAL_ENV`, else `.venv` of the
        repository; None when there is none.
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
    """Write the Pyrefly configuration of the run.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    Path
        A `pyrefly.toml` in the scratch folder: the reference plus the
        search paths of the repository, with absolute paths, and the
        Python of the environment the repository installs, which Pyrefly
        would not find from the scratch folder.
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
    """Give the items of a list of a table as text.

    Parameters
    ----------
    value : object
        A value read from `pyproject.toml`.

    Returns
    -------
    list of str
        The items; empty when the value is not a list.
    """
    if not isinstance(value, list):
        return []
    return [str(item) for item in cast("list[object]", value)]


def _matches(path: str, patterns: list[str]) -> bool:
    """Tell whether a file is named by one of the paths or globs.

    Parameters
    ----------
    path : str
        The file, relative to the root.
    patterns : list of str
        Files, folders or globs, relative to the root.

    Returns
    -------
    bool
        True when a pattern is the file, a folder of it or a glob that
        matches it.
    """
    parts = PurePosixPath(path)
    return any(
        parts.full_match(pattern)
        or parts.is_relative_to(PurePosixPath(pattern))
        for pattern in patterns
    )


def _narrowed(ctx: Context, included: object, excluded: object) -> list[str]:
    """Apply the paths of a tool table to the Python files.

    The tools check the files given on the command line whatever their
    table says, so what the repository declares is applied here.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.
    included : object
        The paths to keep; every file when the list is empty or absent.
    excluded : object
        The paths to leave out.

    Returns
    -------
    list of str
        The files left.
    """
    keep = _strings(included)
    skip = _strings(excluded)
    return [
        path
        for path in _files(ctx)
        if (not keep or _matches(path, keep)) and not _matches(path, skip)
    ]


def _complexity(ctx: Context) -> list[str]:
    """Read the limit of complexity of the reference.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of str
        The `--max-complexity-allowed` option with the reference value.
    """
    path = ctx.reference(LANGUAGE, "complexipy.toml")
    limit = tomllib.loads(path.read_text())["max-complexity-allowed"]
    return ["--max-complexity-allowed", str(limit)]


def _files(ctx: Context) -> list[str]:
    """Give the Python files of the repository.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of str
        The paths relative to the root.
    """
    return ctx.files.get(LANGUAGE, [])


def _pylint_inputs(ctx: Context) -> tuple[list[str], list[str]]:
    """Give the options and the files of the Pylint run.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    tuple of list of str and list of str
        The `--source-roots` option the repository adds and the files
        to lint: those with no part of the path in `ignore` of
        `[tool.pylint.main]`, which Pylint skips only when it walks a
        folder, not for a file named on the command line.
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
    """Give the prefix of the tools that need the project environment.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of str
        `uv run` when the repository has a lock file, else nothing.
    """
    return ["uv", "run"] if (ctx.root / "uv.lock").is_file() else []


def _spec(
    ctx: Context,
    name: str,
    command: list[str],
    parse: Parser,
    **options: Any,
) -> ToolSpec:
    """Build the spec of a tool with the arguments `paths.yaml` adds.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.
    name : str
        The name of the tool in the report.
    command : list of str
        The command line.
    parse : Parser
        The reader of the output.
    **options : Any
        `fix` and `network` of the spec.

    Returns
    -------
    ToolSpec
        The spec; `binary` is the executable the command calls.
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
    """Tell whether a tool has what it needs in the repository.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.
    name : str
        The name of the tool.

    Returns
    -------
    bool
        False for a tool that reads a file the repository lacks: the
        manifest of `deptry`, the baseline of `codeclone` and the lock
        file of `uv audit`.
    """
    needed = _NEEDS.get(name)
    return needed is None or (ctx.root / needed).is_file()


def _semgrep_excludes(ctx: Context) -> list[str]:
    """Give `semgrep` the globs the guides leave out.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of str
        One `--exclude` for each glob of `tree.guides.exclude`.
    """
    return [f"--exclude={glob}" for glob in excluded_globs(ctx.root)]


def _deptry_excludes(ctx: Context) -> list[str]:
    """Give `deptry` the globs the guides leave out.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of str
        `--extend-exclude` options: the ones of `[tool.deptry]`, which
        the command line would replace, and one for each glob of
        `tree.guides.exclude`. Empty when there is no glob.
    """
    globs = excluded_globs(ctx.root)
    if not globs:
        return []
    own = _strings(_table(ctx.root, "deptry").get("extend_exclude"))
    patterns = [*own, *(glob_regex(glob) for glob in globs)]
    return [f"--extend-exclude={pattern}" for pattern in patterns]


def _codeclone(ctx: Context) -> ToolSpec:
    """Build the check of duplicated code.

    `codeclone` has no option that excludes a path, so when
    `tree.guides.exclude` names Python files it runs over a copy of the
    repository without them.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    ToolSpec
        The `codeclone` check.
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
    """List the tools of the Python guide.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        The checks, in the order the report lists them.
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
