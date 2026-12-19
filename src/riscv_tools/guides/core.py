"""Run the checks of the contribution guides over a repository."""

import json
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from riscv_tools.guides import config
from riscv_tools.guides.adapters import ADAPTERS
from riscv_tools.guides.files import (
    GitListingError,
    extra_arguments,
    git_files,
    guide_files,
)
from riscv_tools.guides.model import (
    EXIT_MISSING_TOOL,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATIONS,
    LANGUAGES,
    Context,
    Finding,
    ToolSpec,
    Violation,
)
from riscv_tools.guides.parsers import raw_tail
from riscv_tools.process import NO_LIMIT, clean_environment, run_tool


@dataclass
class Report:
    """What a run of the guides found.

    Attributes
    ----------
    status : int
        The exit status: 0, 1, 2 or 3.
    violations : list of Violation
        The problems found.
    problems : list of str
        Why the run could not start (status 2), or the tools missing
        from the image (status 3).
    tools : dict of str to list of str
        The tools of each language that the repository has.
    guides : str
        The folder the configuration came from.
    packaged : bool
        True when that folder is the copy the package carries.
    """

    status: int = EXIT_OK
    violations: list[Violation] = field(default_factory=list[Violation])
    problems: list[str] = field(default_factory=list[str])
    tools: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    guides: str = ""
    packaged: bool = False

    def counts(self) -> dict[str, int]:
        """Count the violations of each tool.

        Returns
        -------
        dict of str to int
            The count of each `language/tool`, only for those with any.
        """
        count = Counter(f"{v.language}/{v.tool}" for v in self.violations)
        return dict(sorted(count.items()))

    def as_json(self) -> str:
        """Write the report as JSON for the CI.

        Returns
        -------
        str
            An object with the tools, the violations, the counts and
            the status.
        """
        return json.dumps(
            {
                "status": self.status,
                "guides": self.guides,
                "packaged": self.packaged,
                "problems": self.problems,
                "tools": self.tools,
                "summary": self.counts(),
                "violations": [vars(v) for v in self.violations],
            },
            indent=2,
        )

    def as_text(self) -> str:
        """Write the report for a person.

        Returns
        -------
        str
            One line for each violation and problem, then the count of
            each tool.
        """
        lines = [f"check-guides: {p}" for p in self.problems]
        lines.extend(
            f"{v.tool}: {v.path}:{v.line}: {v.code} {v.message}".replace(
                ": :0: ", ": "
            )
            for v in self.violations
        )
        lines.extend(f"{name}: {n}" for name, n in self.counts().items())
        return "\n".join(lines)


def _relative(path: str, root: Path) -> str:
    """Show a path of a tool relative to the repository when inside it.

    Parameters
    ----------
    path : str
        The path as the tool printed it.
    root : Path
        The repository root.

    Returns
    -------
    str
        The path relative to the root, or the path unchanged.
    """
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path


def _execute(spec: ToolSpec, root: Path) -> list[Finding]:
    """Run one tool and read its findings.

    Parameters
    ----------
    spec : ToolSpec
        The tool.
    root : Path
        The repository root.

    Returns
    -------
    list of Finding
        The findings; empty when the tool exits with 0, unless its
        output is the list of problems (`lists`).
    """
    if spec.call is not None:
        return spec.call()
    done = run_tool(
        spec.command,
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env={**clean_environment(), "NO_COLOR": "1", **spec.env},
        timeout=NO_LIMIT,
    )
    if not done.returncode:
        return spec.parse(done.stdout) if spec.lists else []
    output = done.stdout + done.stderr
    found = spec.parse(done.stdout) or spec.parse(output)
    if found:
        return found
    failure = raw_tail(output)
    if spec.network:
        failure = [
            f._replace(message=f"needs the network: {f.message}")
            for f in failure
        ]
    return failure


def _selected(
    root: Path, languages: list[str] | None
) -> tuple[dict[str, list[str]], list[str]]:
    """Choose the languages of a run.

    Parameters
    ----------
    root : Path
        The repository root.
    languages : list of str or None
        The names asked for; None for every language the repository has.

    Returns
    -------
    tuple of dict and list
        The files of each chosen language, and the unknown names.
    """
    present = guide_files(root)
    if languages is None:
        return present, []
    unknown = [name for name in languages if name not in LANGUAGES]
    return {n: present[n] for n in languages if n in present}, unknown


def _missing(specs: list[ToolSpec]) -> list[str]:
    """Find the tools that the image does not have.

    Parameters
    ----------
    specs : list of ToolSpec
        The tools of the run.

    Returns
    -------
    list of str
        One line for each missing program, with the language.
    """
    seen: dict[str, str] = {}
    for spec in specs:
        if spec.binary and shutil.which(spec.binary) is None:
            seen.setdefault(spec.binary, spec.language)
    return [f"{binary} (needed by {lang})" for binary, lang in seen.items()]


def _unused_arguments(root: Path) -> list[str]:
    """Refuse arguments for a check that has no command line.

    Parameters
    ----------
    root : Path
        The repository root.

    Returns
    -------
    list of str
        One problem for each such name under `tree.guides.arguments`,
        which would otherwise be ignored in silence.
    """
    named = extra_arguments(root)
    return [
        f"paths.yaml tree.guides.arguments: {tool} takes none"
        for tool in ("markdown-style", "bash-length")
        if tool in named
    ]


def _build(
    root: Path, files: dict[str, list[str]], scratch: Path, guides: Path
) -> dict[str, list[ToolSpec]]:
    """Ask each adapter for the tools of its language.

    Parameters
    ----------
    root : Path
        The repository root.
    files : dict of str to list of str
        The files of each language.
    scratch : Path
        A folder for generated configuration.
    guides : Path
        The folder with `referencias/`.

    Returns
    -------
    dict of str to list of ToolSpec
        The tools of each language.
    """
    context = Context(root, guides, files, scratch, extra_arguments(root))
    return {name: ADAPTERS[name](context) for name in files}


def _normalized(
    spec: ToolSpec, found: list[Finding], root: Path
) -> list[Violation]:
    """Turn findings into violations with paths inside the repository.

    Parameters
    ----------
    spec : ToolSpec
        The tool that reported them.
    found : list of Finding
        The findings.
    root : Path
        The repository root.

    Returns
    -------
    list of Violation
        The violations.
    """
    return [
        Violation(
            spec.name,
            spec.language,
            _relative(f.path, root) if f.path else "",
            f.line,
            f.code,
            f.message,
        )
        for f in found
    ]


def check_guides(
    root: Path,
    languages: list[str] | None = None,
    fix: bool = False,
    only_list: bool = False,
) -> Report:
    """Check a repository against the contribution guides.

    Parameters
    ----------
    root : Path
        The repository root, a git repository.
    languages : list of str or None
        The languages to check; None for the ones the repository has.
    fix : bool
        Apply the formatters before checking.
    only_list : bool
        Fill `tools` and `problems` without running any tool.

    Returns
    -------
    Report
        The result; status 2 for a wrong use, 3 for a missing tool, 1
        for violations and 0 otherwise.
    """
    guides, packaged = config.guides_folder()
    report = Report(guides=str(guides), packaged=packaged)
    if not (root / ".git").exists():
        report.problems.append(f"{root} is not a git repository")
        report.status = EXIT_USAGE
        return report
    try:
        tracked = git_files(root)
    except GitListingError as err:
        report.problems.append(str(err))
        report.status = EXIT_USAGE
        return report
    if not tracked:
        report.problems.append(f"git tracks no file in {root}")
        report.status = EXIT_USAGE
        return report
    files, unknown = _selected(root, languages)
    if unknown:
        report.problems.append(f"unknown language: {', '.join(unknown)}")
    report.problems.extend(
        config.divergent_copies(root, tracked, guides, frozenset(files))
    )
    if "python" in files:
        report.problems.extend(config.divergent_tables(root))
    report.problems.extend(_unused_arguments(root))
    if report.problems:
        report.status = EXIT_USAGE
        return report
    with tempfile.TemporaryDirectory() as scratch:
        built = _build(root, files, Path(scratch), guides)
        specs = [s for group in built.values() for s in group]
        report.tools = {n: [s.name for s in g] for n, g in built.items()}
        if only_list:
            report.problems = [f"missing {m}" for m in _missing(specs)]
            return report
        return _run(report, specs, root, fix)


def _run(
    report: Report, specs: list[ToolSpec], root: Path, fix: bool
) -> Report:
    """Run the tools and fill the report.

    Parameters
    ----------
    report : Report
        The report to fill.
    specs : list of ToolSpec
        The tools to run.
    root : Path
        The repository root.
    fix : bool
        Apply the formatters first.

    Returns
    -------
    Report
        The same report with its status and violations.
    """
    missing = _missing(specs)
    if missing:
        report.problems = [f"missing {m}" for m in missing]
        report.status = EXIT_MISSING_TOOL
        return report
    for spec in specs:
        if fix and spec.fix:
            run_tool(
                spec.fix,
                cwd=root,
                check=False,
                capture_output=True,
                timeout=NO_LIMIT,
            )
        report.violations.extend(_normalized(spec, _execute(spec, root), root))
    report.status = EXIT_VIOLATIONS if report.violations else EXIT_OK
    return report
