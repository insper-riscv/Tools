"""Find the configuration of the guides and keep a repository to it."""

import filecmp
import os
import tomllib
from pathlib import Path
from typing import Any, cast

ENVIRONMENT = "ORG_GUIDES_DIR"
DEFAULT_DIR = Path("/opt/org-guides")
PACKAGED = Path(__file__).resolve().parent / "packaged"
# A configuração do VSG é a do módulo `vhdl_style` quando a pasta dos
# guias não traz a sua.
_VSG_MODULE = Path(__file__).resolve().parent.parent / "vhdl_style"
_VSG_FILES = ("vsg.yaml", "vsg-board.yaml")
_VSG_SOURCE = "riscv_tools/vhdl_style/"

# Standalone files a repository must not keep different from the
# reference of the organization: file name and the language folder.
_LOCAL_COPIES: dict[str, tuple[str, ...]] = {
    "ruff.toml": ("python",),
    ".ruff.toml": ("python",),
    ".pydocstyle": ("python",),
    "pylintrc": ("python",),
    ".pylintrc": ("python",),
    "pylint.toml": ("python",),
    "pycodestyle.cfg": ("python",),
    "pyrightconfig.json": ("python",),
    "pyrefly.toml": ("python",),
    "complexipy.toml": ("python",),
    ".clang-format": ("c-cpp",),
    ".clang-tidy": ("c-cpp",),
    ".hadolint.yaml": ("dockerfile",),
    ".shellcheckrc": ("bash",),
    ".editorconfig": ("bash",),
    "markdown.yaml": ("markdown",),
    "rustfmt.toml": ("rust",),
    ".rustfmt.toml": ("rust",),
    "clippy.toml": ("rust",),
    ".clippy.toml": ("rust",),
    "analysis_options.yaml": ("dart", "flutter"),
    "vsg.yaml": ("vhdl",),
    "vsg-board.yaml": ("vhdl",),
}
_PACKAGED_COPY = "guides/packaged/referencias/"
# Names a tool also reads, by the name the reference has.
_REFERENCE_NAME = {
    ".ruff.toml": "ruff.toml",
    "pylintrc": "pylint.toml",
    ".pylintrc": "pylint.toml",
    ".rustfmt.toml": "rustfmt.toml",
    ".clippy.toml": "clippy.toml",
}
# What a repository may add to the tables of `pyproject.toml`: paths and
# exceptions of its own, never a rule set (guide of Python, section 2).
_ALLOWED: dict[str, frozenset[str]] = {
    "ruff": frozenset({"exclude", "extend-exclude", "src", "lint", "format"}),
    "pyright": frozenset(
        {"extraPaths", "stubPath", "venvPath", "venv", "exclude"}
    ),
    "pyrefly": frozenset(
        {"search-path", "project-includes", "project-excludes"}
    ),
    "pylint": frozenset({"main"}),
    "complexipy": frozenset({"paths", "exclude"}),
    # `ignore` fica de fora: desliga regras no repositório inteiro.
    "deptry": frozenset(
        {
            "exclude",
            "extend_exclude",
            "per_rule_ignores",
            "known_first_party",
            "known_third_party",
            "package_module_name_map",
            "pep621_dev_dependency_groups",
            "optional_dependencies_dev_groups",
            "non_dev_dependency_groups",
            "requirements_files",
            "requirements_files_dev",
            "experimental_namespace_package",
            "ignore_notebooks",
        }
    ),
}
_ALLOWED_NESTED: dict[tuple[str, str], frozenset[str]] = {
    ("ruff", "lint"): frozenset({"per-file-ignores"}),
    ("ruff", "format"): frozenset({"exclude"}),
    ("pylint", "main"): frozenset({"ignore", "source-roots"}),
}


class ManifestError(ValueError):
    """The `pyproject.toml` of the repository cannot be read."""


def vsg_reference(guides: Path, name: str) -> Path:
    """Give the configuration of the VSG that a run uses.

    Parameters
    ----------
    guides : Path
        The folder with `referencias/`.
    name : str
        `vsg.yaml` or `vsg-board.yaml`.

    Returns
    -------
    Path
        The file of `referencias/vhdl/`, else the one of the
        `vhdl_style` module.
    """
    found = guides / "referencias" / "vhdl" / name
    return found if found.is_file() else _VSG_MODULE / name


def guides_folder() -> tuple[Path, bool]:
    """Find the folder with the configuration of the guides.

    Returns
    -------
    tuple of Path and bool
        The folder that has `referencias/` and whether it is the copy
        the package carries because no folder of the image exists. The
        folder comes from `ORG_GUIDES_DIR`, else `/opt/org-guides`.
    """
    chosen = Path(os.environ.get(ENVIRONMENT, DEFAULT_DIR))
    if (chosen / "referencias").is_dir():
        return chosen, False
    return PACKAGED, True


def _references(name: str, guides: Path) -> list[Path]:
    """Give the reference files that a local copy may stand for.

    Parameters
    ----------
    name : str
        The name of the local file.
    guides : Path
        The folder with `referencias/`.

    Returns
    -------
    list of Path
        The reference files that exist; one for each language folder
        that has a file of that name.
    """
    if name in _VSG_FILES:
        return [vsg_reference(guides, name)]
    target = _REFERENCE_NAME.get(name, name)
    folders = _LOCAL_COPIES.get(name, ())
    found = [guides / "referencias" / f / target for f in folders]
    return [path for path in found if path.is_file()]


def divergent_copies(
    root: Path, files: list[str], guides: Path, languages: frozenset[str]
) -> list[str]:
    """List the local copies of a configuration that differ.

    Parameters
    ----------
    root : Path
        The repository root.
    files : list of str
        The tracked files, relative to the root.
    guides : Path
        The folder with `referencias/`.
    languages : frozenset of str
        The languages of the run; a file of another one is not checked.

    Returns
    -------
    list of str
        One problem for each file that has a reference and differs.
    """
    problems: list[str] = []
    for path in files:
        name = path.rsplit("/", 1)[-1]
        references = _references(name, guides)
        covered = any(
            ("dart" if folder == "flutter" else folder) in languages
            for folder in _LOCAL_COPIES.get(name, ())
        )
        own = _PACKAGED_COPY in path or _VSG_SOURCE in path
        if own or not references or not covered:
            continue
        if not any(
            filecmp.cmp(root / path, ref, shallow=False) for ref in references
        ):
            problems.append(f"{path} differs from {name} of the guide")
    return problems


def tool_tables(root: Path) -> dict[str, Any]:
    """Read the `[tool]` tables of the `pyproject.toml`.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    dict of str to Any
        The tables; empty when there is no `pyproject.toml`.

    Raises
    ------
    ManifestError
        The file is not valid TOML or not UTF-8 text.
    """
    manifest = root / "pyproject.toml"
    if not manifest.is_file():
        return {}
    try:
        data = tomllib.loads(manifest.read_text("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as err:
        message = f"pyproject.toml is not valid TOML: {err}"
        raise ManifestError(message) from err
    return cast("dict[str, Any]", data.get("tool", {}))


def divergent_tables(root: Path) -> list[str]:
    """List the rule sets that `pyproject.toml` defines on its own.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    list of str
        One problem for each key of a tool table that sets a rule the
        guide already sets, or the reason the file cannot be read.
    """
    problems: list[str] = []
    try:
        tables = tool_tables(root)
    except ManifestError as err:
        return [str(err)]
    for tool, allowed in _ALLOWED.items():
        table = cast("dict[str, Any]", tables.get(tool, {}))
        for key, value in table.items():
            nested = _ALLOWED_NESTED.get((tool, key))
            if key not in allowed:
                problems.append(f"pyproject.toml [tool.{tool}] sets {key}")
            elif nested is not None and isinstance(value, dict):
                problems.extend(
                    f"pyproject.toml [tool.{tool}.{key}] sets {inner}"
                    for inner in cast("dict[str, Any]", value)
                    if inner not in nested
                )
    return problems
