"""The one place that starts a subprocess.

The package runs programs of the toolchain (GHDL, GCC, Spike, Quartus,
git and others) with argument lists it builds itself. Every one of
those runs goes through `Tool`, which gives these guarantees.

- The program comes in by name, and the name has to match the list of
  names the caller allows (`KNOWN_TOOLS` by default). It is resolved to
  an absolute path with `shutil.which`, so the `PATH` is read once and
  the program that runs is the one that was checked.
- A relative path, a path with `..`, an empty name, a name outside the
  list and a program that isn't there are refused with
  `ToolRefusedError`.
- No shell reads the arguments. They are `str` or `Path`, and a NUL or
  an empty one is refused (unless `allow_empty` says otherwise).
- Arguments that come from a configuration or from outside go in
  `external`, and one that starts with `-` is refused, or it is put
  after a `--` when `dashdash` is set.
- The timeout has to be given (`NO_LIMIT` says so on purpose).
- The environment is the one of the process minus what looks like a
  secret, and `env=` replaces it entirely.
"""

import fnmatch
import glob
import os
import shutil
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

NO_LIMIT: float | None = None
QUICK: float = 120.0

KNOWN_TOOLS: tuple[str, ...] = (
    "ghdl",
    "sby",
    "yosys",
    "spike",
    "clang*",
    "git",
    "tee",
    "sh",
    "bash",
    "make",
    "tclsh",
    "docker",
    "lsusb",
    "udevadm",
    "jtagconfig",
    "quartus_*",
    "nios2-*",
    "shfmt",
    "shellcheck",
    "hadolint",
    "dart",
    "uv",
    "uvx",
    "ruff",
    "pyright",
    "pyrefly",
    "pylint",
    "pycodestyle",
    "pydocstyle",
    "complexipy",
    "semgrep",
    "radon",
    "typos",
    "isort",
    "deptry",
    "codeclone",
    "vsg",
    "cargo",
    "rustfmt",
    "riscv-tools",
    "python*",
    "gcc",
    "g++",
    "nm",
    "objcopy",
    "objdump",
    "size",
    "riscv*-*",
)
_SENSITIVE = ("*TOKEN*", "*SECRET*", "*PASSWORD*", "*KEY*", "GH_*", "SSH_*")


class ToolRefusedError(ValueError):
    """The program or an argument broke a guarantee of `Tool`."""


class ToolTimeoutError(RuntimeError):
    """The program ran past its timeout and was killed."""


@dataclass(frozen=True)
class External:
    """Arguments that come from a configuration or from outside.

    Attributes
    ----------
    values : tuple of str or Path
        The arguments; they go last on the command line.
    dashdash : bool
        Put `--` before them, which lets them start with `-`. Without
        it one that starts with `-` is refused.
    """

    values: tuple[str | Path, ...] = ()
    dashdash: bool = False


def clean_environment(
    base: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Give an environment without the variables that look like secrets.

    Parameters
    ----------
    base : mapping of str to str, optional
        The environment to clean; that of the process by default.

    Returns
    -------
    dict of str to str
        The variables whose name matches none of the secret patterns.
    """
    source = os.environ if base is None else base
    return {
        name: value
        for name, value in source.items()
        if not any(fnmatch.fnmatch(name.upper(), p) for p in _SENSITIVE)
    }


def _text(item: object, allow_empty: bool) -> str:
    """Check one argument and give it as text.

    Parameters
    ----------
    item : object
        The argument.
    allow_empty : bool
        Accept an empty one.

    Returns
    -------
    str
        The argument as text.

    Raises
    ------
    ToolRefusedError
        It is neither `str` nor `Path`, has a NUL or is empty.
    """
    if not isinstance(item, (str, Path)):
        raise ToolRefusedError(f"{item!r} is neither str nor Path")
    value = str(item)
    if "\0" in value:
        raise ToolRefusedError("an argument has a NUL")
    if not value and not allow_empty:
        raise ToolRefusedError("an argument is empty")
    return value


def _refuse_shell(options: Mapping[str, Any]) -> None:
    """Refuse the options that would let a shell read the command.

    Parameters
    ----------
    options : mapping of str to Any
        The options for `subprocess`.

    Raises
    ------
    ToolRefusedError
        `shell` is true or `executable` is set.
    """
    if options.get("shell") or "executable" in options:
        raise ToolRefusedError("no shell and no other executable")


class Tool:
    """A program that may be run, resolved and checked once.

    Parameters
    ----------
    name : str or Path
        The name of the program, or the absolute path of it.
    allowed : iterable of str, optional
        The name patterns the caller allows (`fnmatch`); `KNOWN_TOOLS`
        by default.
    allow_empty : bool, optional
        Accept an empty argument.

    Raises
    ------
    ToolRefusedError
        The name is empty, relative, outside the list or not found.
    """

    def __init__(
        self,
        name: str | Path,
        allowed: Iterable[str] = KNOWN_TOOLS,
        allow_empty: bool = False,
    ) -> None:
        self.path = self._resolve(str(name), tuple(allowed))
        self.allow_empty = allow_empty

    @staticmethod
    def _resolve(name: str, allowed: tuple[str, ...]) -> str:
        """Check a name and turn it into an absolute path.

        Parameters
        ----------
        name : str
            The name or absolute path of the program.
        allowed : tuple of str
            The name patterns allowed.

        Returns
        -------
        str
            The absolute path of the program.

        Raises
        ------
        ToolRefusedError
            The name breaks one of the rules.
        """
        if not name or "\0" in name:
            raise ToolRefusedError("the program has no usable name")
        base = Path(name).name
        if not any(fnmatch.fnmatch(base, pattern) for pattern in allowed):
            raise ToolRefusedError(f"{base} is not an allowed program")
        if "/" in name and not name.startswith("/"):
            raise ToolRefusedError(f"{name} is a relative path")
        if ".." in Path(name).parts:
            raise ToolRefusedError(f"{name} has a '..' part")
        found = shutil.which(name)
        if found is None:
            raise ToolRefusedError(f"{name} was not found")
        return found

    def _argv(
        self, args: Sequence[object], external: External | None
    ) -> list[str]:
        """Check the arguments and put the whole command in order.

        Parameters
        ----------
        args : sequence of object
            The arguments the code wrote.
        external : External or None
            The arguments that come from outside the code.

        Returns
        -------
        list of str
            The program and its arguments.

        Raises
        ------
        ToolRefusedError
            An argument is refused.
        """
        argv = [self.path, *(_text(a, self.allow_empty) for a in args)]
        if external is None or not external.values:
            return argv
        outside = [_text(a, self.allow_empty) for a in external.values]
        if external.dashdash:
            return [*argv, "--", *outside]
        if any(item.startswith("-") for item in outside):
            raise ToolRefusedError("an external argument starts with '-'")
        return [*argv, *outside]

    def run(
        self,
        args: Sequence[str | Path],
        *,
        timeout: float | None,
        external: External | None = None,
        env: Mapping[str, str] | None = None,
        **options: Any,
    ) -> subprocess.CompletedProcess[Any]:
        """Run the program to its end.

        Parameters
        ----------
        args : sequence of str or Path
            The arguments the code wrote.
        timeout : float or None
            Seconds before the program is killed; `NO_LIMIT` for none.
        external : External, optional
            Arguments from a configuration or from outside.
        env : mapping of str to str, optional
            The whole environment; the cleaned one of the process by
            default.
        **options : Any
            The other options of `subprocess.run` (`cwd`, `input`,
            `check`, `capture_output`, `text`, `stdout`...).

        Returns
        -------
        subprocess.CompletedProcess
            The result.

        Raises
        ------
        ToolRefusedError
            An argument, or an option such as `shell`, is refused.
        ToolTimeoutError
            The program ran past the timeout.
        """
        argv = self._argv(args, external)
        _refuse_shell(options)
        check = bool(options.pop("check", False))
        environment = clean_environment() if env is None else dict(env)
        done: subprocess.CompletedProcess[Any]
        try:
            done = cast(
                "subprocess.CompletedProcess[Any]",
                subprocess.run(
                    argv,
                    timeout=timeout,
                    check=check,
                    env=environment,
                    **options,
                ),
            )
        except subprocess.TimeoutExpired as error:
            raise ToolTimeoutError(
                f"{argv[0]} ran past {timeout} s"
            ) from error
        return done

    def popen(
        self,
        args: Sequence[str | Path],
        *,
        external: External | None = None,
        env: Mapping[str, str] | None = None,
        **options: Any,
    ) -> subprocess.Popen[Any]:
        """Start the program and leave it running.

        Parameters
        ----------
        args : sequence of str or Path
            The arguments the code wrote.
        external : External, optional
            Arguments from a configuration or from outside.
        env : mapping of str to str, optional
            The whole environment; the cleaned one by default.
        **options : Any
            The other options of `subprocess.Popen`.

        Returns
        -------
        subprocess.Popen
            The started process.

        Raises
        ------
        ToolRefusedError
            An argument, or an option such as `shell`, is refused.
        """
        argv = self._argv(args, external)
        _refuse_shell(options)
        environment = clean_environment() if env is None else dict(env)
        return subprocess.Popen(argv, env=environment, **options)


def run_tool(
    argv: Sequence[str | Path],
    *,
    timeout: float | None,
    allowed: Iterable[str] = KNOWN_TOOLS,
    **options: Any,
) -> subprocess.CompletedProcess[Any]:
    """Run a command whose first item is the program.

    Parameters
    ----------
    argv : sequence of str or Path
        The program and its arguments.
    timeout : float or None
        Seconds before it is killed; `NO_LIMIT` for none.
    allowed : iterable of str, optional
        The name patterns allowed for the program.
    **options : Any
        The options of `Tool.run`.

    Returns
    -------
    subprocess.CompletedProcess
        The result.

    Raises
    ------
    ToolRefusedError
        The command is empty or breaks a guarantee.
    """
    if not argv:
        raise ToolRefusedError("the command is empty")
    return Tool(argv[0], allowed).run(argv[1:], timeout=timeout, **options)


def start_tool(
    argv: Sequence[str | Path],
    *,
    allowed: Iterable[str] = KNOWN_TOOLS,
    **options: Any,
) -> subprocess.Popen[Any]:
    """Start a command whose first item is the program.

    Parameters
    ----------
    argv : sequence of str or Path
        The program and its arguments.
    allowed : iterable of str, optional
        The name patterns allowed for the program.
    **options : Any
        The options of `Tool.popen`.

    Returns
    -------
    subprocess.Popen
        The started process.

    Raises
    ------
    ToolRefusedError
        The command is empty or breaks a guarantee.
    """
    if not argv:
        raise ToolRefusedError("the command is empty")
    return Tool(argv[0], allowed).popen(argv[1:], **options)


def allow_only(program: str | Path) -> tuple[str, ...]:
    """Allow just the program that a configuration or a person chose.

    Parameters
    ----------
    program : str or Path
        The program, by name or by absolute path.

    Returns
    -------
    tuple of str
        Its base name with the glob characters escaped, for the
        `allowed` argument.
    """
    return (glob.escape(Path(program).name),)
