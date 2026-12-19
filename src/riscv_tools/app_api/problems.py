"""Gather every problem of a platform, as the app shows them."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from riscv_tools import board_check, memory_map
from riscv_tools.app_api.envelope import Problem
from riscv_tools.board_generate.core import GenerateRequest, generate
from riscv_tools.board_schema import Catalog
from riscv_tools.memory_map.core import peripheral_list
from riscv_tools.new_project.asic_design import load_design
from riscv_tools.new_project.spec import ASIC, SIMULATION
from riscv_tools.top_generator.asic import render_asic_top

_CODE = re.compile(r"^(?:ERROR \w+: )?([VG]-?[A-Z]?\d+)\b")
_PERIPHERAL = re.compile(r"\bperipheral (\w+)")
_FAILURES = (ValueError, OSError, KeyError, TypeError)


@dataclass(frozen=True)
class Checked:
    """The findings of a platform and the files of its board top.

    Parameters
    ----------
    problems : tuple of Problem
        Every finding.
    files : Mapping of str to str
        The rendered board project; empty when it was not rendered.
    """

    problems: tuple[Problem, ...]
    files: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def passed(self) -> bool:
        """True when no finding is an error."""
        return all(item.severity != "error" for item in self.problems)


def problem(message: str, severity: str = "error", code: str = "") -> Problem:
    """Build a problem, reading the rule and the peripheral it names.

    Parameters
    ----------
    message : str
        The message of the rule.
    severity : str
        `error`, `warning` or `note`.
    code : str
        The code of the rule; empty reads it from the message.

    Returns
    -------
    Problem
        The problem.
    """
    found = _CODE.match(message)
    named = _PERIPHERAL.search(message)
    path = ("peripherals", named[1]) if named else ()
    return Problem(
        severity, message, code or (found[1] if found else "check"), path
    )


def _console_problems(loaded: Mapping[str, Any]) -> list[Problem]:
    """Check that a project platform has the UART of its console."""
    boardless = (SIMULATION, ASIC)
    if not loaded.get("boards") and loaded.get("target") not in boardless:
        return []
    names = {str(item["name"]) for item in peripheral_list(dict(loaded))}
    if "UART" in names:
        return []
    console = loaded.get("console", "jtag")
    message = (
        f"the console {console} needs the peripheral UART; the board top "
        "does not elaborate and the programs do not compile without it"
    )
    return [Problem("error", message, "console", ("peripherals", "UART"))]


def _severity(item: memory_map.Mismatch) -> str:
    """Say how serious a mismatch of the map is for the app.

    A `config_pkg` behind the platform is what every change looks like
    before it is generated, so it only warns; the app saves it and
    generates later.
    """
    stale = item.check == "config-pkg" and item.detail.startswith(
        "out of date"
    )
    return "warning" if stale else "error"


def _map_problems(platform: Path, root: Path) -> list[Problem]:
    """Check the map and the board rules of a platform."""
    loaded = memory_map.load_platform(platform)
    _, mismatches = memory_map.check_memory_map(platform, root)
    found = _console_problems(loaded)
    found += [problem(str(item), _severity(item)) for item in mismatches]
    return found + [
        problem(
            str(item), "error" if item.level == "E" else "warning", item.rule
        )
        for item in board_check.check_platform_file(platform, root)
    ]


def _render(platform: Path, root: Path) -> Checked:
    """Render the map files and the board project, in memory.

    A simulation has no board project, and an ASIC platform has only
    its top, rendered to find what it refuses.
    """
    memory_map.render_all(platform, root)
    target = memory_map.load_platform(platform).get("target")
    if target == SIMULATION:
        return Checked(())
    if target == ASIC:
        render_asic_top(load_design(root, platform).top)
        return Checked(())
    catalog = Catalog.for_root(root)
    done = generate(
        GenerateRequest(platform, None, catalog.boards, catalog.chips)
    )
    found = tuple(problem(text, "warning") for text in done.warnings)
    return Checked(found, done.files)


def check_platform(platform: Path, root: Path) -> Checked:
    """Check a platform file as `new-project` would build it.

    Parameters
    ----------
    platform : Path
        The platform file.
    root : Path
        The workspace root.

    Returns
    -------
    Checked
        The findings; the board project is rendered only when the map
        and the board rules have no error.
    """
    try:
        found = Checked(tuple(_map_problems(platform, root)))
    except _FAILURES as error:
        parts = str(error).split("; ")
        return Checked(tuple(problem(part) for part in parts))
    if not found.passed:
        return found
    try:
        rendered = _render(platform, root)
    except _FAILURES as error:
        return Checked((*found.problems, problem(str(error))))
    return Checked((*found.problems, *rendered.problems), rendered.files)
