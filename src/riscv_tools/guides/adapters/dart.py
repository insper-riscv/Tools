"""Dart and Flutter: `dart format` and `dart analyze`."""

import shutil
from pathlib import Path

from riscv_tools.guides import parsers
from riscv_tools.guides.model import Context, Finding, ToolSpec
from riscv_tools.process import NO_LIMIT, run_tool

LANGUAGE = "dart"


def packages(ctx: Context) -> list[str]:
    """List the folders that hold a Dart or Flutter package.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of str
        The folders of each `pubspec.yaml`, relative to the root.
    """
    return [
        path.rpartition("/")[0] or "."
        for path in ctx.files.get(LANGUAGE, [])
        if path.rsplit("/", 1)[-1] == "pubspec.yaml"
    ]


def _guide_folder(root: Path, package: str) -> str:
    """Pick the reference of a package: Flutter or plain Dart.

    Parameters
    ----------
    root : Path
        The repository root.
    package : str
        The folder of the package.

    Returns
    -------
    str
        `flutter` when the pubspec depends on the Flutter SDK, else
        `dart`.
    """
    text = (root / package / "pubspec.yaml").read_text()
    return "flutter" if "sdk: flutter" in text else "dart"


def _analyze(ctx: Context, package: str) -> list[Finding]:
    """Run `dart analyze` in a package with the reference options.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.
    package : str
        The folder of the package.

    Returns
    -------
    list of Finding
        The diagnostics; the reference file is placed in the package
        for the run only when the package has no `analysis_options.yaml`
        and is removed afterwards.
    """
    folder = ctx.root / package
    options = folder / "analysis_options.yaml"
    placed = not options.exists()
    if placed:
        shutil.copy(
            ctx.reference(
                _guide_folder(ctx.root, package), "analysis_options.yaml"
            ),
            options,
        )
    try:
        done = run_tool(
            [
                "dart",
                "analyze",
                "--fatal-infos",
                *ctx.arguments("dart-analyze"),
            ],
            cwd=folder,
            capture_output=True,
            text=True,
            check=False,
            timeout=NO_LIMIT,
        )
    finally:
        if placed:
            options.unlink()
    text = done.stdout + done.stderr
    if not done.returncode:
        return []
    found = parsers.dart_analyze_lines(text) or parsers.raw_tail(text)
    return [
        f._replace(path=f"{package}/{f.path}" if package != "." else f.path)
        if f.path
        else f
        for f in found
    ]


def _analyze_all(ctx: Context) -> list[Finding]:
    """Run `dart analyze` in every package.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of Finding
        The diagnostics of all the packages.
    """
    return [f for package in packages(ctx) for f in _analyze(ctx, package)]


def specs(ctx: Context) -> list[ToolSpec]:
    """List the tools of the Dart and Flutter guides.

    Parameters
    ----------
    ctx : Context
        The repository and the guides folder.

    Returns
    -------
    list of ToolSpec
        `dart format` over the sources and `dart analyze` in each
        package.
    """
    files = [f for f in ctx.files.get(LANGUAGE, []) if f.endswith(".dart")]
    extra = ctx.arguments("dart-format")
    format_command = ["dart", "format", "-o", "none", *extra]
    formatter = ToolSpec(
        "dart-format",
        LANGUAGE,
        "dart",
        [*format_command, "--set-exit-if-changed", *files],
        parsers.listed_files(
            "not formatted by dart format", "format", "Changed "
        ),
        fix=["dart", "format", *extra, *files],
    )
    analyzer = ToolSpec(
        "dart-analyze",
        LANGUAGE,
        "dart",
        ["dart", "analyze"],
        parsers.dart_analyze_lines,
        call=lambda: _analyze_all(ctx),
    )
    return [formatter, analyzer] if files else [analyzer]
