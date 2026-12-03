"""The subcommand of the ASIC target; it prints JSON."""

import argparse
import json
from functools import partial
from pathlib import Path
from typing import Any

from riscv_tools import asic
from riscv_tools.app_api import envelope
from riscv_tools.app_api.envelope import ApiError, Problem, Reply
from riscv_tools.cli.common import project_root

REPORT_FILE = "asic-check.json"


def _design(args: argparse.Namespace) -> asic.AsicDesign:
    """Read the platform of the command line."""
    root = project_root(args)
    path = root / args.platform_file
    if not path.is_file():
        raise ApiError("not_found", f"no platform {args.platform_file}")
    try:
        return asic.load_design(root, path)
    except ValueError as error:
        raise ApiError("invalid_platform", str(error)) from error


def _out(args: argparse.Namespace, design: asic.AsicDesign) -> Path:
    """Give the folder of the files that are not part of the project."""
    out = Path(args.out) if args.out else Path("build/asic") / design.slug
    return out if out.is_absolute() else design.root / out


def _relative(design: asic.AsicDesign, path: Path) -> str:
    """Write a path from the workspace root when it is inside it."""
    root = design.root.resolve()
    full = path.resolve()
    if full.is_relative_to(root):
        return full.relative_to(root).as_posix()
    return full.as_posix()


def _generate(args: argparse.Namespace) -> Reply:
    """Write the files of the design."""
    design = _design(args)
    done = asic.generate_files(design, _out(args, design))
    return Reply(
        {
            "top": design.top.entity,
            "files": {
                name: _relative(design, path)
                for name, path in done.files.items()
            },
            "sources": list(done.sources),
            "macros": [macro.as_json() for macro in done.macros],
        }
    )


def _check(args: argparse.Namespace) -> Reply:
    """Synthesize and check the design, and keep the report."""
    design = _design(args)
    out = _out(args, design)
    result = asic.check_design(design, out)
    problems = tuple(
        Problem(item.severity, item.message, item.code)
        for item in result.findings
    )
    data: dict[str, Any] = {"passed": result.passed, **result.data}
    out.mkdir(parents=True, exist_ok=True)
    report = out / REPORT_FILE
    data["report"] = _relative(design, report)
    data["netlist"] = (
        _relative(design, out / "netlist.v") if "cells" in data else None
    )
    findings = [item.as_json() for item in problems]
    report.write_text(
        json.dumps({"data": data, "problems": findings}, indent=2) + "\n",
        encoding="utf-8",
    )
    if not result.passed:
        raise ApiError(
            "check_failed", "the netlist did not pass", problems, data
        )
    return Reply(data, problems)


def cmd_asic(args: argparse.Namespace) -> None:
    """Implement `riscv-tools asic generate|check`.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: args.action, args.root,
        args.platform_file and args.out.
    """
    action = _check if args.action == "check" else _generate
    envelope.run(f"asic.{args.action}", partial(action, args))
