"""The subcommand that checks the library a request links with."""

import argparse
import sys
from pathlib import Path

from riscv_tools import multilib
from riscv_tools.app_api.envelope import ApiError, Problem, Reply, run
from riscv_tools.cli.common import project_root
from riscv_tools.libs_build.image import generator_available
from riscv_tools.memory_map.core_profile import infer, legacy_to_core
from riscv_tools.multilib.report import result_data, text_report
from riscv_tools.multilib.requests import of_core

_COMMAND = "check-multilib"


def _check_options(args: argparse.Namespace) -> None:
    """Refuse a command line that asks for none or two things.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Raises
    ------
    ValueError
        The combination of options is not one of the modes.
    """
    pair = args.march is not None or args.mabi is not None
    platform = args.platform is not None
    everything = args.all is not None
    profile_alone = args.profile is not None and not platform
    if pair + platform + everything + profile_alone != 1:
        raise ValueError(
            "give one of: --march with --mabi, --platform, the global "
            "--profile (alone or with --platform), or --all"
        )
    if pair and (args.march is None or args.mabi is None):
        raise ValueError("--march and --mabi go together")


def single_request(args: argparse.Namespace) -> multilib.Request:
    """Read the one request of the command line.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    multilib.Request
        The pair asked for, or the one derived from the profile or the
        platform. With both, the profile replaces the one of the
        platform and the extras of the platform stay.
    """
    if args.march is not None:
        return multilib.Request(args.march, args.mabi, "command line")
    if args.platform is None:
        return multilib.of_profile(args.profile)
    path = project_root(args) / args.platform
    request = multilib.of_platform(path, args.platform)
    if args.profile is None:
        return request
    extras = _extras_of(path)
    return of_core(
        legacy_to_core(args.profile, extras),
        f"{args.platform} with profile {args.profile}",
    )


def _extras_of(path: Path) -> list[str]:
    """Read the extras of a platform file, which a profile keeps.

    Parameters
    ----------
    path : Path
        A platform file with a valid `core` block.

    Returns
    -------
    list of str
        The extensions outside the specification of the profiles.
    """
    core = multilib.core_block(path)
    return infer(core, None, check_profile=False)[1]


def _collect(
    args: argparse.Namespace,
) -> tuple[list[multilib.Request], list[str]]:
    """List the requests to check and the files that could not be read.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    tuple of (list of multilib.Request, list of str)
        The requests and the messages.
    """
    if args.all is None:
        return [single_request(args)], []
    roots = [Path(folder) for folder in args.all] or [project_root(args)]
    return multilib.discover(roots)


def _results(
    toolchain: multilib.Toolchain,
    requests: list[multilib.Request],
    generator: bool,
) -> list[tuple[multilib.Result, list[str]]]:
    """Check each distinct pair once.

    Parameters
    ----------
    toolchain : multilib.Toolchain
        The toolchain.
    requests : list of multilib.Request
        The requests, which may repeat a pair.
    generator : bool
        Whether the libraries the image lacks can be generated.

    Returns
    -------
    list of tuple of (multilib.Result, list of str)
        Each result with every source of its pair.
    """
    grouped: dict[tuple[str, str], list[str]] = {}
    for request in requests:
        grouped.setdefault((request.march, request.abi), []).append(
            request.source
        )
    return [
        (
            multilib.check_request(toolchain, march, abi, generator),
            sources,
        )
        for (march, abi), sources in grouped.items()
    ]


def _check(
    args: argparse.Namespace,
) -> tuple[
    multilib.Toolchain,
    list[tuple[multilib.Result, list[str]]],
    list[str],
]:
    """Do the work of the command.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    tuple
        The toolchain, the results and the files that could not be read.
    """
    _check_options(args)
    requests, broken = _collect(args)
    toolchain = multilib.Toolchain(
        args.gcc, args.readelf or multilib.readelf_of(args.gcc)
    )
    generator = generator_available(args.libs_build, args.gcc)
    return toolchain, _results(toolchain, requests, generator), broken


def _reply(args: argparse.Namespace) -> Reply:
    """Answer with the JSON document of the Tools.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments.

    Returns
    -------
    Reply
        The data when every request passes.

    Raises
    ------
    ApiError
        `check_failed`, with the findings and the data, when a request
        fails or a file cannot be read.
    """
    toolchain, results, broken = _check(args)
    data = {
        "toolchain": {"gcc": args.gcc, "version": toolchain.version()},
        "requests": [result_data(*found) for found in results],
        "unreadable": broken,
    }
    problems = [
        Problem(
            found.severity,
            f"{result.march}/{result.abi}: {found.message}",
            found.code,
        )
        for result, _ in results
        for found in result.findings
    ]
    problems += [Problem("error", message, "unreadable") for message in broken]
    failed = sum(not result.ok for result, _ in results) + len(broken)
    if failed:
        raise ApiError(
            "check_failed", f"{failed} check(s) failed", problems, data
        )
    return Reply(data, tuple(problems))


def cmd_check_multilib(args: argparse.Namespace) -> None:
    """Implement `riscv-tools check-multilib`.

    Asks the GCC which library variant each `-march` and `-mabi` pair
    links with, reads what the objects of those libraries record and
    fails when they do not serve the request.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments: uses args.march, args.mabi,
        args.platform, args.profile, args.all, args.root, args.gcc,
        args.readelf and args.json.

    Returns
    -------
    None
        Prints the report; exits with status 1 when a check fails.
    """
    if args.json:
        run(_COMMAND, lambda: _reply(args))
    try:
        _, results, broken = _check(args)
    except (ValueError, OSError, RuntimeError) as error:
        sys.exit(f"{_COMMAND}: {error}")
    print(text_report(results))
    for message in broken:
        print(f"error: [unreadable] {message}", file=sys.stderr)
    if broken or not all(result.ok for result, _ in results):
        sys.exit(1)
