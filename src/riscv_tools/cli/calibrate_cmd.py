"""The subcommands of the fit check: calibrate and check-fit."""

import argparse
import shlex
import shutil
import socket
import sys
import tempfile
from pathlib import Path
from typing import Any

from riscv_tools import calibration, fit_estimate, quartus_reports
from riscv_tools.cli.common import project_root


def _log(message: str) -> None:
    """Print a progress message."""
    print(message, flush=True)


def _run(args: argparse.Namespace, root: Path, plan: Any) -> None:
    """Measure the profiles (`calibrate run`)."""
    # A pasta padrão é nova e só do usuário: um nome fixo no temporário
    # compartilhado poderia ser criado antes por outra pessoa, e a
    # medida apaga o que acha nela.
    work = Path(args.work_dir or tempfile.mkdtemp(prefix="calibration-"))
    _log(f"work directory: {work}")
    settings = calibration.Settings(
        project=root,
        work_dir=work,
        out_dir=root / args.raw,
        lock=Path(
            args.lock
            or Path(tempfile.gettempdir()) / f"quartus-{_host()}.lock"
        ),
        tools=calibration.Tools(
            riscv_tools=tuple(shlex.split(args.riscv_tools)),
            quartus_sh=args.quartus_sh,
        ),
        run=calibration.RunOptions(
            keep=args.keep, log=_log, stop_after=args.stop_after
        ),
    )
    only: list[str] = args.only.split(",") if args.only else []
    try:
        calibration.run_all(plan, settings, only)
    finally:
        if not args.work_dir and not args.keep:
            shutil.rmtree(work, ignore_errors=True)


def _require(args: argparse.Namespace, *options: str) -> None:
    """Refuse an action that lacks one of its file options.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.action and each option.
    *options : str
        Names of the options the action needs.

    Raises
    ------
    ValueError
        If one of them was not given.
    """
    for option in options:
        if getattr(args, option) is None:
            raise ValueError(f"{args.action} needs --{option}")


def _fit(args: argparse.Namespace, root: Path, plan: Any) -> None:
    """Write the table of the family (`calibrate fit`)."""
    _require(args, "table")
    records = calibration.load_records(root / args.raw)
    content = calibration.fit_table(plan, records)
    calibration.write_table(content, root / args.table)
    error_pct = content["error"]
    print(
        f"calibration written: {args.table} (rms "
        f"{error_pct['rms_pct']}%, holdout max {error_pct['max_pct']}%)"
    )


def _verify(args: argparse.Namespace, root: Path, plan: Any) -> None:
    """Compare the table with another device (`calibrate verify`)."""
    _require(args, "table", "output")
    table = fit_estimate.load_table(
        root / args.table, fit_estimate.DEFAULT_VOCABULARY
    )
    records = calibration.load_records(root / args.raw)
    content = calibration.verify_table(plan, table, records, args.anchor)
    calibration.write_table(content, root / args.output)
    print(
        f"verification written: {args.output} (anchored max "
        f"{content['anchored_max_pct']}%, as is {content['max_pct']}%)"
    )


def cmd_calibrate(args: argparse.Namespace) -> None:
    """Implement `riscv-tools calibrate run|fit|verify`.

    ``run`` measures the profiles of a family with the compile command
    of the project and writes a raw record per profile; ``fit`` reads
    the records and writes the calibration table of the family;
    ``verify`` compares that table with the records of another device
    of the family. Doesn't touch args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.action, args.profiles, args.raw,
        args.table, args.output, args.anchor, args.work_dir, args.lock,
        args.riscv_tools, args.quartus_sh, args.stop_after, args.only,
        args.keep and args.root.

    Returns
    -------
    None
        Prints the progress; exits with status 1 on a failed
        measurement, fit or verification.
    """
    root = project_root(args)
    plan = calibration.load_profile_list(root / args.profiles)
    action = {"run": _run, "fit": _fit, "verify": _verify}[args.action]
    try:
        action(args, root, plan)
    except (RuntimeError, ValueError) as error:
        print(f"calibrate: {error}", file=sys.stderr)
        sys.exit(1)


def _host() -> str:
    """Name the machine for its lock file."""
    return socket.gethostname().split(".")[0]


def cmd_check_fit(args: argparse.Namespace) -> None:
    """Implement `riscv-tools check-fit`.

    Reads the fitter summary (and report) a compilation left and lists
    every resource over the capacity of the board at once (V14).
    Doesn't touch args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.reports, args.board and
        args.root.

    Returns
    -------
    None
        Prints the findings; exits with status 1 when one is an error
        and with status 2 when the reports or the board are unreadable.
    """
    root = project_root(args)
    reports = root / args.reports
    try:
        summary = next(iter(sorted(reports.glob("*.fit.summary"))), None)
        report = next(iter(sorted(reports.glob("*.fit.rpt"))), None)
        usage = quartus_reports.parse_fit_report(
            report.read_text(encoding="utf-8") if report else "",
            summary.read_text(encoding="utf-8") if summary else None,
        )
        capacity = fit_estimate.load_capacity(root / args.board)
    except (OSError, ValueError, KeyError) as error:
        print(f"check-fit: {error}", file=sys.stderr)
        sys.exit(2)
    findings = fit_estimate.report_findings(usage, capacity)
    for finding in findings:
        print(f"FIT {finding.message}", file=sys.stderr)
    if any(item.severity == "E" for item in findings):
        sys.exit(1)
    print("fit OK: no resource over its capacity")
