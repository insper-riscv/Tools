"""The subcommand that works on a project made by `new-project`."""

import argparse
import sys
from functools import partial
from pathlib import Path

from riscv_tools import memory_map, project
from riscv_tools.app_api import base as app_base
from riscv_tools.app_api import envelope
from riscv_tools.app_api.envelope import ApiError, Reply
from riscv_tools.migrate.command import MigrateRequest, migrate
from riscv_tools.process import NO_LIMIT, run_tool


def _find(args: argparse.Namespace) -> tuple[Path, project.Manifest]:
    """Find the project the command works on.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.dir.

    Returns
    -------
    tuple of (Path, Manifest)
        The project folder and its manifest; exits with status 1 when
        there is none.
    """
    try:
        return project.find_manifest(Path(args.dir).resolve())
    except (FileNotFoundError, ValueError) as error:
        print(f"project: {error}", file=sys.stderr)
        sys.exit(1)


def _run(command: list[str], cwd: Path) -> None:
    """Run a command and exit with its status when it fails.

    Parameters
    ----------
    command : list of str
        The command.
    cwd : Path
        The working folder.
    """
    print("+", " ".join(command), flush=True)
    status = run_tool(
        command, cwd=cwd, check=False, timeout=NO_LIMIT
    ).returncode
    if status:
        sys.exit(status)


def _flash(folder: Path, manifest: project.Manifest, image: Path) -> None:
    """Program the board with an image.

    Parameters
    ----------
    folder : Path
        The project folder.
    manifest : Manifest
        The project.
    image : Path
        The `.mif` of the program.
    """
    try:
        command = project.flash_command(folder, manifest, image)
    except (FileNotFoundError, ValueError) as error:
        print(f"project: {error}", file=sys.stderr)
        sys.exit(1)
    _run(command, project.flash_folder(folder, manifest))


def _build(folder: Path, manifest: project.Manifest, stop_after: str) -> None:
    """Compile the Quartus project of a project with a board.

    Parameters
    ----------
    folder : Path
        The project folder.
    manifest : Manifest
        The project.
    stop_after : str
        The last Quartus step to run.
    """
    try:
        command = project.build_command(folder, manifest, stop_after)
    except ValueError as error:
        print(f"project: {error}", file=sys.stderr)
        sys.exit(1)
    _run(command, manifest.repo_path(folder))


def _doctor(folder: Path, manifest: project.Manifest) -> None:
    """Print the checks of the project and exit 1 if one fails.

    Parameters
    ----------
    folder : Path
        The project folder.
    manifest : Manifest
        The project.
    """
    checks = [
        *project.check_files(folder, manifest),
        *project.check_quartus(),
        project.check_cable(
            idcode=project.board_idcode(
                manifest.repo_path(folder), manifest.board
            )
        ),
    ]
    print(project.render(checks))
    if not project.passed(checks):
        sys.exit(1)


def _migrate(args: argparse.Namespace) -> Reply:
    """Run `project migrate` from the command line.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.dir, args.migrate_board,
        args.to, args.base and args.dry_run.

    Returns
    -------
    Reply
        The new project and what is pending.

    Raises
    ------
    ApiError
        If an option is missing or the migration is refused.
    """
    if not args.migrate_board or not args.to:
        raise ApiError("invalid_request", "migrate needs --board and --to")
    base = Path(args.base) if args.base else app_base.default_base()
    return migrate(
        MigrateRequest(
            Path(args.dir),
            args.migrate_board,
            Path(args.to),
            base,
            args.dry_run,
        )
    )


def cmd_project(args: argparse.Namespace) -> None:
    """Implement `riscv-tools project`.

    Works on the project whose `project.yaml` is in `--dir` or above
    it: `build` compiles the Quartus project without programming the
    board, `flash` programs the board with an image while holding the
    lock of the board, `doctor` checks the files, the Quartus tools
    and the JTAG cable, and `help` prints how to compile and run a
    program. `migrate` answers a JSON document: it makes the project
    of another board in a new folder and never writes the original.
    Doesn't touch args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.action, args.target, args.dir,
        args.stop_after, args.lang and the ones of `migrate`.

    Returns
    -------
    None
        Exits the process with the status of the command that failed.
    """
    if args.action == "migrate":
        envelope.run("project.migrate", partial(_migrate, args))
    folder, manifest = _find(args)
    repo = manifest.repo_path(folder)
    if args.action == "doctor":
        _doctor(folder, manifest)
    elif args.action == "help":
        platform = memory_map.load_platform(
            repo / manifest.platform / "platform.yaml"
        )
        render = (
            project.render_base_help
            if manifest.has_platform_base(folder)
            else project.render_tests_help
        )
        print(render(args.lang, manifest, platform))
    elif args.action == "build":
        _build(folder, manifest, args.stop_after)
    elif args.target is None or not Path(args.target).is_file():
        print("project: flash needs the .mif of a program", file=sys.stderr)
        sys.exit(1)
    else:
        _flash(folder, manifest, Path(args.target))
