"""The subcommand that creates a project for a known board."""

import argparse
import subprocess
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from riscv_tools import memory_map, new_project
from riscv_tools.app_api import base as app_base
from riscv_tools.app_api import envelope, spec_file
from riscv_tools.app_api.envelope import ApiError, Reply
from riscv_tools.new_project import ProjectSpec


def _spec(args: argparse.Namespace) -> ProjectSpec:
    """Read the choices of the project off the command line.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.project_title,
        args.project_board,
        args.project_profile, args.instr, args.data, args.icache,
        args.dcache, args.target, args.console and args.software.

    Returns
    -------
    ProjectSpec
        The choices; a memory option that was not given stays None.

    Raises
    ------
    ValueError
        If the name or the board is missing, or a size or a cache is
        malformed.
    """
    needs_board = args.target == "fpga"
    if args.project_title is None or (
        needs_board and args.project_board is None
    ):
        raise ValueError("give --new and --board, or --spec")
    title = new_project.check_title(args.project_title)
    return ProjectSpec(
        name=new_project.slugify(title),
        title=title,
        board=args.project_board or "",
        target=args.target,
        software=args.software,
        console=args.console,
        profile=args.project_profile,
        instr_bytes=None
        if args.instr is None
        else new_project.parse_size(args.instr),
        data_bytes=None
        if args.data is None
        else new_project.parse_size(args.data),
        peripherals=(
            ()
            if args.project_peripherals is None
            else new_project.parse_peripherals(args.project_peripherals)
        ),
        icache_bits=(
            None
            if args.icache is None
            else new_project.parse_cache(args.icache)
        ),
        dcache_bits=(
            None
            if args.dcache is None
            else new_project.parse_cache(args.dcache)
        ),
    )


def _workspace_maker(args: argparse.Namespace) -> Callable[[Path], None]:
    """Choose how the workspace of the project is made.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.base and args.source.

    Returns
    -------
    Callable of Path
        Copies the local base of `--base`, or downloads from
        `--source`.
    """
    if args.base:
        return partial(app_base.copy_base, Path(args.base))
    return partial(new_project.fetch_workspace, args.source)


def _request(
    args: argparse.Namespace, spec: ProjectSpec, *, generate: bool
) -> new_project.Request:
    """Build the request of a project from the command line."""
    return new_project.Request(
        spec,
        Path(args.dir),
        _workspace_maker(args),
        Path(args.repo) if args.repo else None,
        generate,
        args.lang,
    )


def _paths(project: new_project.Project) -> dict[str, Any]:
    """Describe a project as the contract does."""
    folder = project.created.folder
    config = folder / "config.yaml"
    return {
        "project": str(project.folder),
        "workspace": str(project.workspace),
        "slug": folder.name,
        "platform": project.created.platform.as_posix(),
        "config": config.as_posix()
        if (project.workspace / config).is_file()
        else None,
    }


def _from_spec(args: argparse.Namespace) -> Reply:
    """Make the project a spec document asks for.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.spec and the ones of the
        folders.

    Returns
    -------
    Reply
        The paths of the project.

    Raises
    ------
    ApiError
        If the document or a choice is not accepted, or a step fails.
    """
    text = (
        sys.stdin.read()
        if args.spec == "-"
        else Path(args.spec).read_text(encoding="utf-8")
    )
    asked = spec_file.read_spec(text)
    spec = asked.spec
    data: dict[str, Any] = {"target": spec.target, "board": spec.board or None}
    try:
        project = new_project.create_project(
            _request(args, spec, generate=asked.generate)
        )
    except new_project.GenerationError as error:
        data |= _paths(error.project) | {"generated": False}
        raise ApiError("generation_failed", str(error), data=data) from error
    except new_project.ChoiceError as error:
        raise ApiError(error.code, str(error)) from error
    return Reply(data | _paths(project) | {"generated": asked.generate})


def cmd_new_project(args: argparse.Namespace) -> None:
    """Implement `riscv-tools new-project`.

    Downloads the `Platform` and the modules (or copies the base of
    `--base`, or takes the workspace of `--repo`), writes the platform
    of the board from the choices, lists it in `paths.yaml`, generates
    the files that follow from it and prints a short help. With
    `--spec` the choices come from a JSON document and the answer is
    one too. Doesn't touch args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments of `new-project`.

    Returns
    -------
    None
        Prints the help or the document; exits with status 1 when a
        choice is not accepted, the download fails or a generation step
        fails.
    """
    if args.spec:
        envelope.run("new-project", partial(_from_spec, args))
    try:
        spec = _spec(args)
        project = new_project.create_project(
            _request(args, spec, generate=not args.no_generate)
        )
    except (
        ValueError,
        OSError,
        RuntimeError,
        ApiError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"new-project: {error}", file=sys.stderr)
        sys.exit(1)
    created = project.created
    platform = memory_map.load_platform(project.workspace / created.platform)
    print(
        new_project.render_help(
            args.lang,
            new_project.Summary(
                project.folder,
                project.workspace,
                created.folder,
                spec.board or spec.target,
                platform,
                spec.display,
            ),
        )
    )
