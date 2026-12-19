"""Verify that a repository follows the layout all of them share.

Each rule looks at one aspect of the tree and returns a list of
problems. A rule applies to some kinds of repository.

| Rule                | What it checks                          |
| ------------------- | --------------------------------------- |
| `standard-files`    | The files every repository of its kind  |
|                     | has                                     |
| `language-pairs`    | `README`, `CONTRIBUTING` and `AUTHORS`  |
|                     | in both languages, and every            |
|                     | `docs/pt-br` file mirrored in `docs/en` |
| `vhdl-location`     | No `.vhd` outside `src/`, `base/src/`   |
|                     | and `tests/vhdl/`                       |
| `common-submodule`  | Common-Components mounted at            |
|                     | `src/common`                            |
| `folder-names`      | Lowercase folder names without spaces   |
|                     | or accents                              |
| `entity-coverage`   | A test for every entity of `src/` and a |
|                     | proof for the ones named in `paths.yaml` |
| `manifest`          | The `provides` manifest of `paths.yaml` |
|                     | lists every `.vhd` of `src/` once, only |
|                     | files that exist, and acyclic           |
|                     | dependencies (skipped without it)       |
| `provides-required` | A VHDL repository declares `provides`   |
|                     | (`tree.require_provides` decides the    |
|                     | other kinds)                            |
| `vhdl-style`        | Opt-in: the VHDL style guide, as        |
|                     | `check-vhdl-style` checks it            |
| `purity`            | Opt-in: no board, FPGA family or vendor |
|                     | primitive name outside the vendor       |
|                     | folders (`altera/`, `boards/`)          |

The repository's `paths.yaml` may carry a `tree` section to name the
folders that are identifiers of the ISA or of a peripheral and so keep
their capitals (`I`, `Zicsr`, `UART`):

```yaml
tree:
  identifier_folders: [I, M, Zicsr, ISA]
```

The opt-in rule runs only when `only` names it.
"""

import configparser
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

from riscv_tools.repo_walk import directories, list_files, tree_config
from riscv_tools.tree_check.coverage import rule_entity_coverage
from riscv_tools.tree_check.manifest import (
    rule_manifest,
    rule_provides_required,
)
from riscv_tools.tree_check.purity import rule_purity
from riscv_tools.vhdl_style import check_vhdl_style

KINDS = (
    "common-components",
    "core",
    "memory",
    "peripherals",
    "top",
    "tests",
    "certification",
    "infra",
    "tools",
)
_VHDL_KINDS = frozenset(
    {"common-components", "core", "memory", "peripherals", "top"}
)
_COMMON_MOUNT_KINDS = frozenset({"core", "memory", "peripherals"})
_FORMAL_KINDS = frozenset({"core", "memory", "peripherals", "top"})

STANDARD_FILES = (
    ".gitignore",
    "AUTHORS.md",
    "AUTHORS.en.md",
    "CITATION.cff",
    "CONTRIBUTING.md",
    "CONTRIBUTING.en.md",
    "LICENSE",
    "README.md",
    "README.en.md",
    ".github/workflows",
)
VHDL_FILES = (
    "Makefile",
    "paths.yaml",
    "pyproject.toml",
    "uv.lock",
    "src",
    "tests/python/runner.py",
    "tests/python/tests.json",
    "tests/python/unittests",
)
FORMAL_FILES = ("formal/run.py",)
# The shell runner the proofs had before `run.py`; still accepted so the
# repositories can move one at a time.
FORMAL_LEGACY_FILES = ("formal/run.sh",)
_LANGUAGE_PAIRS = ("README", "CONTRIBUTING", "AUTHORS")
_DOCS = Path("docs")
_PT = "pt-br"
_EN = "en"
_COMMON_PATH = "src/common"
_COMMON_REPOSITORY = "Common-Components"
_VHDL_ROOTS = ("src", "base/src", "tests/vhdl")
_FOLDER_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]*")

Rule = Callable[[Path, str, dict[str, Any]], list[str]]


def _rule_standard_files(
    root: Path, kind: str, _config: dict[str, Any]
) -> list[str]:
    """Report the files every repository of the kind must have.

    Parameters
    ----------
    root : Path
        The repository root.
    kind : str
        The kind of repository.
    _config : dict of str to Any
        The `tree` section; unused by this rule.

    Returns
    -------
    list of str
        One problem for each missing file or folder.
    """
    required: list[str] = list(STANDARD_FILES)
    if kind in _VHDL_KINDS:
        required.extend(VHDL_FILES)
    problems = [
        f"missing {path}" for path in required if not (root / path).exists()
    ]
    runners = (*FORMAL_FILES, *FORMAL_LEGACY_FILES)
    if kind in _FORMAL_KINDS and not any((root / p).exists() for p in runners):
        problems.extend(f"missing {path}" for path in FORMAL_FILES)
    return problems


def _markdown(folder: Path) -> set[str]:
    """List the Markdown files under a folder, relative to it.

    Parameters
    ----------
    folder : Path
        The folder to list.

    Returns
    -------
    set of str
        The relative paths in POSIX form, without the `.en.md` twins
        (inside a language folder a document needs none, as in
        `check-guides`); empty when the folder is absent.
    """
    if not folder.is_dir():
        return set()
    return {
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*.md")
        if not path.name.endswith(".en.md")
    }


def _rule_language_pairs(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Report documents that exist in one language and not in the other.

    Parameters
    ----------
    root : Path
        The repository root.
    _kind : str
        The kind of repository; unused by this rule.
    _config : dict of str to Any
        The `tree` section; unused by this rule.

    Returns
    -------
    list of str
        One problem for each document without its counterpart.
    """
    problems: list[str] = []
    for stem in _LANGUAGE_PAIRS:
        portuguese = (root / f"{stem}.md").is_file()
        english = (root / f"{stem}.en.md").is_file()
        if portuguese != english:
            missing = f"{stem}.en.md" if portuguese else f"{stem}.md"
            problems.append(f"missing {missing}, the pair of its other half")
    portuguese_docs = _markdown(root / _DOCS / _PT)
    english_docs = _markdown(root / _DOCS / _EN)
    problems.extend(
        f"missing {_DOCS / _EN / name}, mirror of {_PT}"
        for name in sorted(portuguese_docs - english_docs)
    )
    problems.extend(
        f"missing {_DOCS / _PT / name}, mirror of {_EN}"
        for name in sorted(english_docs - portuguese_docs)
    )
    return problems


def _rule_vhdl_location(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Report VHDL files outside the folders meant for them.

    Parameters
    ----------
    root : Path
        The repository root.
    _kind : str
        The kind of repository; unused by this rule.
    _config : dict of str to Any
        The `tree` section; unused by this rule.

    Returns
    -------
    list of str
        One problem for each `.vhd` outside `src/`, `base/src/` and
        `tests/vhdl/`.
    """
    problems: list[str] = []
    for path in list_files(root, ".vhd"):
        relative = path.relative_to(root).as_posix()
        if not any(relative.startswith(f"{base}/") for base in _VHDL_ROOTS):
            problems.append(
                f"{relative} is outside src/, base/src/ and tests/vhdl/"
            )
    return problems


def _submodule_paths(root: Path) -> dict[str, str]:
    """Read the submodules a repository declares.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    dict of str to str
        The URL of each submodule, keyed by its path; empty when there
        is no `.gitmodules`.
    """
    gitmodules = root / ".gitmodules"
    if not gitmodules.is_file():
        return {}
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(gitmodules.read_text())
    return {
        parser.get(section, "path"): parser.get(section, "url", fallback="")
        for section in parser.sections()
        if parser.has_option(section, "path")
    }


def _rule_common_submodule(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Report a repository that does not mount Common-Components.

    Parameters
    ----------
    root : Path
        The repository root.
    _kind : str
        The kind of repository; unused by this rule.
    _config : dict of str to Any
        The `tree` section; unused by this rule.

    Returns
    -------
    list of str
        One problem when `src/common` is not a Common-Components
        submodule.
    """
    url = _submodule_paths(root).get(_COMMON_PATH)
    if url is None:
        return [f"{_COMMON_PATH} is not declared in .gitmodules"]
    if not url.removesuffix(".git").endswith(_COMMON_REPOSITORY):
        return [f"{_COMMON_PATH} points at {url}, not {_COMMON_REPOSITORY}"]
    return []


def _rule_folder_names(
    root: Path, _kind: str, config: dict[str, Any]
) -> list[str]:
    """Report folders whose names a build tool would split or mangle.

    Quartus (Tcl), GHDL and Make treat a space as a separator, so a
    folder name is lowercase, with `-`, `_` or `.`. The folders
    listed under
    `identifier_folders` in `paths.yaml` name the ISA or a peripheral
    and are accepted as they are.

    Parameters
    ----------
    root : Path
        The repository root.
    _kind : str
        The kind of repository; unused by this rule.
    config : dict of str to Any
        The `tree` section, with the optional `identifier_folders`.

    Returns
    -------
    list of str
        One problem for each folder with an unaccepted name.
    """
    listed = config.get("identifier_folders", [])
    identifiers = (
        {str(name) for name in cast("list[Any]", listed)}
        if isinstance(listed, list)
        else set[str]()
    )
    return [
        f"{directory.relative_to(root).as_posix()}: use lowercase letters,"
        " digits, hyphens, underscores and dots, with no space or accent"
        for directory in directories(root)
        if directory.name not in identifiers
        and not _FOLDER_NAME.fullmatch(directory.name)
    ]


def _rule_vhdl_style(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Report the violations of the VHDL style guide.

    Parameters
    ----------
    root : Path
        The repository root.
    _kind : str
        The kind of repository; unused by this rule.
    _config : dict of str to Any
        The `tree` section; the style check reads its own part.

    Returns
    -------
    list of str
        One problem for each violation, as `check-vhdl-style` reports.
    """
    return check_vhdl_style(root)


_RULES: dict[str, tuple[Rule, frozenset[str]]] = {
    "standard-files": (_rule_standard_files, frozenset(KINDS)),
    "language-pairs": (_rule_language_pairs, frozenset(KINDS)),
    "vhdl-location": (_rule_vhdl_location, _VHDL_KINDS),
    "common-submodule": (_rule_common_submodule, _COMMON_MOUNT_KINDS),
    "folder-names": (_rule_folder_names, _VHDL_KINDS),
    "vhdl-style": (_rule_vhdl_style, _VHDL_KINDS),
    "purity": (rule_purity, _VHDL_KINDS),
    "entity-coverage": (rule_entity_coverage, _VHDL_KINDS),
    "manifest": (rule_manifest, _VHDL_KINDS),
    "provides-required": (rule_provides_required, frozenset(KINDS)),
}
# Rules that run only when `--only` names them: the style check has its
# own CI step, and a repository turns `purity` on when its vendor
# names are inside the vendor folders, so the default run leaves both
# out.
_OPT_IN = frozenset({"vhdl-style", "purity"})


def rule_names(kind: str) -> list[str]:
    """List the rules that apply to a kind of repository.

    Parameters
    ----------
    kind : str
        One of `KINDS`.

    Returns
    -------
    list of str
        The rule names, in the order they run, without the opt-in
        ones (see `opt_in_rules`).

    Raises
    ------
    ValueError
        If the kind is unknown.
    """
    if kind not in KINDS:
        raise ValueError(
            f"unknown kind {kind!r}; use one of {', '.join(KINDS)}"
        )
    return [
        name
        for name, (_, kinds) in _RULES.items()
        if kind in kinds and name not in _OPT_IN
    ]


def opt_in_rules(kind: str) -> list[str]:
    """List the rules that run only when `--only` names them.

    Parameters
    ----------
    kind : str
        One of `KINDS`.

    Returns
    -------
    list of str
        The opt-in rules that apply to the kind, which a repository
        names when it is ready for them.
    """
    return [
        name
        for name, (_, kinds) in _RULES.items()
        if kind in kinds and name in _OPT_IN
    ]


def check_tree(
    root: Path, kind: str, only: Sequence[str] | None = None
) -> list[str]:
    """Run the rules of a kind of repository over its tree.

    Parameters
    ----------
    root : Path
        The repository root.
    kind : str
        One of `KINDS`.
    only : sequence of str, optional
        The rules to run; by default, every rule of the kind. A
        repository that has not finished its reorganization names the
        rules it already meets.

    Returns
    -------
    list of str
        One line for each problem, `<rule> <message>`; empty when the
        tree conforms.

    Raises
    ------
    ValueError
        If the kind or a rule name is unknown, or a named rule does not
        apply to the kind.
    """
    available = rule_names(kind)
    selected = available if only is None else list(only)
    available = [*available, *opt_in_rules(kind)]
    for name in selected:
        if name not in available:
            raise ValueError(
                f"rule {name!r} does not apply to {kind}; "
                f"use one of {', '.join(available)}"
            )
    config = tree_config(root)
    problems: list[str] = []
    for name in selected:
        rule, _ = _RULES[name]
        problems.extend(f"{name} {line}" for line in rule(root, kind, config))
    return problems
