"""The envelope of the JSON documents and the errors they report."""

import json
import os
import subprocess
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, NoReturn

import ruamel.yaml
import yaml

from riscv_tools import __version__

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Problem:
    """One finding about a platform or a request.

    Parameters
    ----------
    severity : str
        `error`, `warning` or `note`.
    message : str
        What is wrong.
    code : str
        The code of the rule, or `check`.
    path : tuple of (str or int), optional
        Where in the platform document; empty when not known.
    """

    severity: str
    message: str
    code: str = "check"
    path: tuple[str | int, ...] = ()

    def as_json(self) -> dict[str, Any]:
        """Write the problem as the contract does."""
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "path": list(self.path) or None,
        }


class ApiError(Exception):
    """A failure the app is told about.

    Parameters
    ----------
    code : str
        One of the codes of the contract.
    message : str
        What failed.
    problems : sequence of Problem, optional
        The findings behind the failure.
    data : dict of {str: Any}, optional
        What was made before the failure.
    """

    def __init__(
        self,
        code: str,
        message: str,
        problems: Sequence[Problem] = (),
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.problems = tuple(problems)
        self.data = data


@dataclass(frozen=True)
class Reply:
    """What a command answers when it succeeds.

    Parameters
    ----------
    data : dict of {str: Any}
        The result.
    problems : tuple of Problem
        Findings that do not stop the command.
    """

    data: dict[str, Any]
    problems: tuple[Problem, ...] = field(default=())


def document(
    command: str,
    data: dict[str, Any] | None,
    problems: Sequence[Problem],
    error: ApiError | None = None,
) -> dict[str, Any]:
    """Build the envelope of a reply or of a failure.

    Parameters
    ----------
    command : str
        Name of the command, such as `platform.show`.
    data : dict of {str: Any} or None
        The result.
    problems : sequence of Problem
        The findings.
    error : ApiError, optional
        The failure; None for a success.

    Returns
    -------
    dict of {str: Any}
        The document.
    """
    found: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": command,
        "tools_version": __version__,
        "ok": error is None,
        "data": data,
        "problems": [problem.as_json() for problem in problems],
    }
    if error is not None:
        found["error"] = {"code": error.code, "message": str(error)}
    return found


@contextmanager
def _output_to_stderr() -> Generator[None]:
    """Send what the steps print, subprocesses included, to stderr."""
    sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)
    try:
        yield
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)


def _failure(error: Exception) -> ApiError:
    """Turn an unplanned failure of a step into one of the contract."""
    if isinstance(error, ApiError):
        return error
    if isinstance(error, subprocess.CalledProcessError):
        return ApiError("git_failed", str(error))
    if isinstance(error, FileExistsError):
        return ApiError("exists", str(error))
    if isinstance(error, FileNotFoundError):
        return ApiError("not_found", str(error))
    return ApiError("invalid_request", str(error))


def run(command: str, action: Callable[[], Reply]) -> NoReturn:
    """Run a command, print its document and leave.

    Parameters
    ----------
    command : str
        Name of the command.
    action : Callable
        Does the work and gives the reply.
    """
    try:
        with _output_to_stderr():
            reply = action()
    except (
        ApiError,
        ValueError,
        OSError,
        RuntimeError,
        subprocess.CalledProcessError,
        yaml.YAMLError,
        ruamel.yaml.YAMLError,
    ) as error:
        failure = _failure(error)
        found = document(command, failure.data, failure.problems, failure)
        status = 1
    else:
        found = document(command, reply.data, reply.problems)
        status = 0
    print(json.dumps(found, indent=2, ensure_ascii=False))
    sys.exit(status)
