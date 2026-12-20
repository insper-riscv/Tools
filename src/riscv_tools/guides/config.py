"""Acha a configuração dos guias e mantém o repositório nela."""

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

# Arquivos avulsos que um repositório não pode manter diferentes da
# referência da organização: nome do arquivo e pasta da linguagem.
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
# Nomes que uma ferramenta também lê, pelo nome que a referência tem.
_REFERENCE_NAME = {
    ".ruff.toml": "ruff.toml",
    "pylintrc": "pylint.toml",
    ".pylintrc": "pylint.toml",
    ".rustfmt.toml": "rustfmt.toml",
    ".clippy.toml": "clippy.toml",
}
# O que um repositório pode acrescentar às tabelas do `pyproject.toml`:
# caminhos e exceções próprios, nunca um conjunto de regras (guia de
# Python, seção 2).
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
    """O `pyproject.toml` do repositório não pode ser lido."""


def vsg_reference(guides: Path, name: str) -> Path:
    """Dá a configuração do VSG que uma execução usa.

    Parameters
    ----------
    guides : Path
        A pasta com `referencias/`.
    name : str
        `vsg.yaml` ou `vsg-board.yaml`.

    Returns
    -------
    Path
        O arquivo de `referencias/vhdl/`, ou então o do módulo
        `vhdl_style`.
    """
    found = guides / "referencias" / "vhdl" / name
    return found if found.is_file() else _VSG_MODULE / name


def guides_folder() -> tuple[Path, bool]:
    """Acha a pasta com a configuração dos guias.

    Returns
    -------
    tuple of Path and bool
        A pasta que tem `referencias/` e se ela é a cópia que o pacote
        traz porque não existe pasta na imagem. A pasta vem de
        `ORG_GUIDES_DIR`, ou então de `/opt/org-guides`.
    """
    chosen = Path(os.environ.get(ENVIRONMENT, DEFAULT_DIR))
    if (chosen / "referencias").is_dir():
        return chosen, False
    return PACKAGED, True


def _references(name: str, guides: Path) -> list[Path]:
    """Dá as referências que uma cópia local pode representar.

    Parameters
    ----------
    name : str
        O nome do arquivo local.
    guides : Path
        A pasta com `referencias/`.

    Returns
    -------
    list of Path
        Os arquivos de referência que existem; um para cada pasta de
        linguagem que tem um arquivo com esse nome.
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
    """Lista as cópias locais de configuração que diferem.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    files : list of str
        Os arquivos rastreados, relativos à raiz.
    guides : Path
        A pasta com `referencias/`.
    languages : frozenset of str
        As linguagens da execução; o arquivo de outra não é conferido.

    Returns
    -------
    list of str
        Um problema para cada arquivo que tem referência e difere dela.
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
    """Lê as tabelas `[tool]` do `pyproject.toml`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    dict of str to Any
        As tabelas; vazio quando não há `pyproject.toml`.

    Raises
    ------
    ManifestError
        O arquivo não é TOML válido ou não é texto UTF-8.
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
    """Lista os conjuntos de regras que o `pyproject.toml` cria.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    list of str
        Um problema para cada chave de uma tabela de ferramenta que
        define uma regra que o guia já define, ou o motivo de o arquivo
        não poder ser lido.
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
