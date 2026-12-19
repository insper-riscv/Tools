"""Read each hand-written copy of the memory map and compare it."""

import re
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.memory_map import interrupts
from riscv_tools.memory_map.config_coherence import coherence_problems
from riscv_tools.memory_map.core import (
    Mismatch,
    address_bits,
    load_platform,
    platform_list,
)
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.problems import platform_problems
from riscv_tools.memory_map.profile import resolve, xlen_of
from riscv_tools.memory_map.symbol_table import symbol_table
from riscv_tools.memory_map.validation import hex_text


def _read_values(check: dict[str, Any], path: Path) -> list[str]:
    """Read the raw value text(s) a check points at.

    Parameters
    ----------
    check : dict of {str: Any}
        The check: `pattern` (one capture group) or `yaml` (dotted
        path).
    path : Path
        The file to read.

    Returns
    -------
    list of str
        One entry per match; empty when nothing matched.

    Raises
    ------
    ValueError
        If the check has neither `pattern` nor `yaml`.
    """
    if "pattern" in check:
        pattern = re.compile(check["pattern"], re.MULTILINE)
        return [m.group(1) for m in pattern.finditer(path.read_text())]
    if "yaml" in check:
        node: Any = yaml.safe_load(path.read_text())
        for key in str(check["yaml"]).split("."):
            if not isinstance(node, dict) or key not in node:
                return []
            node = cast(dict[str, Any], node)[key]
        return [str(node)]
    raise ValueError("check needs `pattern` or `yaml`")


def _check_name(check: dict[str, Any]) -> str:
    """Name a check by its `name`, or else by file and value."""
    return str(check.get("name") or f"{check['file']}: {check['expect']}")


def skipped_checks(platform_path: Path, root: Path) -> list[Mismatch]:
    """List the optional checks that are not run: their file is absent.

    Parameters
    ----------
    platform_path : Path
        The platform YAML.
    root : Path
        The project root the checks' files are relative to.

    Returns
    -------
    list of Mismatch
        One entry per skipped check, with its name and file.
    """
    return [
        Mismatch(_check_name(c), c["file"], "optional file not found")
        for c in platform_list(load_platform(platform_path), "checks")
        if c.get("optional") and not (root / c["file"]).is_file()
    ]


def _run_check(
    check: dict[str, Any],
    root: Path,
    table: dict[str, int],
    require_optional: bool,
) -> list[Mismatch]:
    """Run one check.

    Parameters
    ----------
    check : dict of {str: Any}
        The check: `file`, `pattern` or `yaml`, `expect`, and optionally
        `name`, `optional` (skip when the file is absent).
    root : Path
        The project root the file is relative to.
    table : dict of {str: int}
        The map's symbols.
    require_optional : bool
        Report an absent file of an optional check as a disagreement.

    Returns
    -------
    list of Mismatch
        Empty when every match equals the expected value.
    """
    name = _check_name(check)
    path = root / check["file"]
    if not path.is_file():
        if check.get("optional") and not require_optional:
            return []
        return [Mismatch(name, check["file"], "file not found")]
    try:
        expected = evaluate(check["expect"], table)
        raw = _read_values(check, path)
    except (ValueError, OSError, re.error, yaml.YAMLError) as exc:
        return [Mismatch(name, check["file"], str(exc))]
    if not raw:
        return [
            Mismatch(name, check["file"], "nothing matched: the copy moved")
        ]
    problems: list[Mismatch] = []
    for text in raw:
        problem = _compare(check, name, text, expected)
        if problem is not None:
            problems.append(problem)
    return problems


def _compare(
    check: dict[str, Any], name: str, text: str, expected: int
) -> Mismatch | None:
    """Compare one value read from a file with the expected one.

    Parameters
    ----------
    check : dict of {str: Any}
        The check, for its `file` and `expect`.
    name : str
        The check's name.
    text : str
        The raw value text.
    expected : int
        The expected value.

    Returns
    -------
    Mismatch or None
        The disagreement, or None when the values are equal.
    """
    try:
        actual = evaluate(text)
    except ValueError as exc:
        return Mismatch(name, check["file"], str(exc))
    if actual == expected:
        return None
    return Mismatch(
        name,
        check["file"],
        f"found {text.strip()} ({hex_text(actual)}), "
        f"expected {check['expect']} ({hex_text(expected)})",
    )


def _wants_profile(platform: dict[str, Any]) -> bool:
    """Say whether the checks need the generics of the profile.

    They do with `interrupts:` and with `address_bits` below `xlen`; an
    invalid width or profile name is left to the checks to report.
    """
    if interrupts.declared(platform):
        return True
    try:
        return address_bits(platform) < xlen_of(platform)
    except ValueError:
        return False


def _profile_problems(
    platform: dict[str, Any], platform_path: Path
) -> list[Mismatch]:
    """Run the platform checks, with the profile when they need it.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    platform_path : Path
        The platform YAML, which locates the profile specification.

    Returns
    -------
    list of Mismatch
        The problems of the platform; the failure to resolve the profile
        is one of them.
    """
    generics = None
    if _wants_profile(platform):
        try:
            generics = resolve(platform, platform_path)[1]
        except ValueError as error:
            return [Mismatch("platform", "", str(error))]
    return platform_problems(platform, generics)


def check_memory_map(
    platform_path: Path, root: Path, *, require_optional: bool = False
) -> tuple[int, list[Mismatch]]:
    """Validate a platform's map and check every copy against it.

    When the platform writes both the package of the map and the
    `config_pkg` (`generate.vhdl` and `generate.config_pkg`), the two
    files must agree on the constants they both carry.

    Parameters
    ----------
    platform_path : Path
        The platform YAML.
    root : Path
        The project root the checks' files are relative to.
    require_optional : bool, optional
        Fail an optional check whose file is absent, instead of
        skipping it, by default False.

    Returns
    -------
    tuple of (int, list of Mismatch)
        How many checks ran, and the disagreements (empty when all
        agree).
    """
    platform = load_platform(platform_path)
    problems = _profile_problems(platform, platform_path)
    if problems:
        return 0, problems
    table = symbol_table(platform)
    checks = platform_list(platform, "checks")
    for check in checks:
        problems += _run_check(check, root, table, require_optional)
    problems += coherence_problems(platform, root)
    return len(checks), problems
