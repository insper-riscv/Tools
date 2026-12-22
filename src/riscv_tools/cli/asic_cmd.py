"""O subcomando do alvo ASIC, que imprime JSON."""

import argparse
import json
from functools import partial
from pathlib import Path
from typing import Any

from riscv_tools import asic
from riscv_tools.app_api import envelope
from riscv_tools.app_api.envelope import ApiError, Problem, Reply
from riscv_tools.cli.common import overrides_from, project_root

REPORT_FILE = "asic-check.json"


def _design(args: argparse.Namespace) -> asic.AsicDesign:
    """Lê a plataforma da linha de comando."""
    root = project_root(args)
    path = root / args.platform_file
    if not path.is_file():
        raise ApiError("not_found", f"no platform {args.platform_file}")
    try:
        return asic.load_design(root, path, overrides_from(args))
    except ValueError as error:
        raise ApiError("invalid_platform", str(error)) from error


def _out(args: argparse.Namespace, design: asic.AsicDesign) -> Path:
    """Dá a pasta dos arquivos que não fazem parte do projeto."""
    out = Path(args.out) if args.out else Path("build/asic") / design.slug
    return out if out.is_absolute() else design.root / out


def _relative(design: asic.AsicDesign, path: Path) -> str:
    """Escreve o caminho a partir da raiz quando está dentro dela."""
    root = design.root.resolve()
    full = path.resolve()
    if full.is_relative_to(root):
        return full.relative_to(root).as_posix()
    return full.as_posix()


def _generate(args: argparse.Namespace) -> Reply:
    """Escreve os arquivos do projeto."""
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
    """Sintetiza e confere o projeto e guarda o relatório."""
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
    """Implementa `riscv-tools asic generate|check`.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com args.action, args.root, args.platform_file
        e args.out.
    """
    action = _check if args.action == "check" else _generate
    envelope.run(f"asic.{args.action}", partial(action, args))
