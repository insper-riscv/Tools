"""Records shared by the checks of the contribution guides."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

EXIT_OK = 0
EXIT_VIOLATIONS = 1
EXIT_USAGE = 2
EXIT_MISSING_TOOL = 3

LANGUAGES = (
    "python",
    "vhdl",
    "c-cpp",
    "rust",
    "bash",
    "dockerfile",
    "markdown",
    "dart",
)


class Finding(NamedTuple):
    """One problem as a parser reads it from the output of a tool.

    Attributes
    ----------
    path : str
        The file, relative to the repository when it is inside it;
        empty when the tool names none.
    line : int
        The line, 0 when the tool names none.
    code : str
        The rule or message code, empty when the tool has none.
    message : str
        What is wrong.
    """

    path: str
    line: int
    code: str
    message: str


@dataclass(frozen=True)
class Violation:
    """One problem found by a tool in a repository.

    Attributes
    ----------
    tool : str
        The tool that reported it.
    language : str
        The language of the guide it belongs to.
    path : str
        The file, relative to the repository; empty when none.
    line : int
        The line, 0 when none.
    code : str
        The rule or message code.
    message : str
        What is wrong.
    """

    tool: str
    language: str
    path: str
    line: int
    code: str
    message: str


Parser = Callable[[str], list[Finding]]


@dataclass(frozen=True)
class _ToolCommand:
    """What it takes to run one tool and read what it says.

    Attributes
    ----------
    name : str
        The name shown in the report.
    language : str
        The language the tool checks.
    binary : str
        The executable that must exist; the first word of the command
        unless the tool runs through another program (`uv run`).
    command : list of str
        The command line, run from the repository root.
    parse : Parser
        Turns the combined output into findings.
    """

    name: str
    language: str
    binary: str
    command: list[str]
    parse: Parser


@dataclass(frozen=True)
class ToolSpec(_ToolCommand):
    """How to run one tool and read what it says.

    Besides the fields of `_ToolCommand` (name, language, binary,
    command and parse), it tells how to fix, whether it needs the
    network and what to run in place of the command.

    Attributes
    ----------
    fix : list of str or None
        The command that applies the changes of a formatter; None for a
        tool that only reads.
    network : bool
        True when the tool needs the network; it fails without it.
    call : Callable or None
        A function run in place of the command, for a check that lives
        in this package; it returns the findings.
    env : dict of str to str
        Variables added to the cleaned environment of the process.
    lists : bool
        True for a tool whose output names the problems even when it
        exits with 0, as old versions of `shfmt -l` do.
    """

    fix: list[str] | None = None
    network: bool = False
    call: Callable[[], list[Finding]] | None = None
    env: dict[str, str] = field(default_factory=dict[str, str])
    lists: bool = False


@dataclass
class Context:
    """What an adapter needs to build the commands of its language.

    Attributes
    ----------
    root : Path
        The repository root.
    guides : Path
        The folder with `referencias/<language>/`.
    files : dict of str to list of str
        The files of each language, relative to the root.
    scratch : Path
        A folder for the configurations the adapter generates.
    extra : dict of str to list of str
        The arguments `paths.yaml` adds for each tool (`tree.guides`).
    """

    root: Path
    guides: Path
    files: dict[str, list[str]]
    scratch: Path
    extra: dict[str, list[str]] = field(default_factory=dict[str, list[str]])

    def arguments(self, tool: str) -> list[str]:
        """Give the arguments `paths.yaml` adds to a tool.

        Parameters
        ----------
        tool : str
            The name of the tool in the report.

        Returns
        -------
        list of str
            The arguments; empty when the repository adds none.
        """
        return self.extra.get(tool, [])

    def reference(self, language: str, name: str) -> Path:
        """Give the reference file of a language.

        Parameters
        ----------
        language : str
            The language folder under `referencias/`.
        name : str
            The file name.

        Returns
        -------
        Path
            The path of the file in the guides folder.
        """
        return self.guides / "referencias" / language / name
