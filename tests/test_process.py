"""The guarantees of `Tool`, the one place that starts a subprocess."""

import inspect
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_in, check_not_in

from riscv_tools.process import (
    NO_LIMIT,
    External,
    Tool,
    ToolRefusedError,
    ToolTimeoutError,
    allow_only,
    clean_environment,
    run_tool,
    start_tool,
)

PYTHON = sys.executable
PRINT_ARGS = "import sys; print(repr(sys.argv[1:]))"


def _run(*args: str, **options: Any) -> subprocess.CompletedProcess[str]:
    """Run the interpreter with a program and some arguments."""
    return run_tool(
        [PYTHON, "-c", PRINT_ARGS, *args],
        timeout=30,
        capture_output=True,
        text=True,
        **options,
    )


def test_a_name_outside_the_list_is_refused() -> None:
    """Only the names the caller allows run."""
    with pytest.raises(ToolRefusedError, match="not an allowed"):
        Tool("curl")
    with pytest.raises(ToolRefusedError, match="not an allowed"):
        run_tool(["ls", "."], timeout=NO_LIMIT, allowed=["git"])


def test_a_relative_or_empty_name_is_refused() -> None:
    """A path that depends on the folder is never run."""
    for name in ("./git", "bin/git", "../git"):
        with pytest.raises(ToolRefusedError, match="relative"):
            Tool(name, allowed=["git"])
    with pytest.raises(ToolRefusedError):
        Tool("", allowed=["*"])


def test_a_program_that_is_not_there_is_refused() -> None:
    """A name that `which` does not find is an error, not a guess."""
    with pytest.raises(ToolRefusedError, match="not found"):
        Tool("no-such-program-here", allowed=["no-such-*"])


def test_the_program_is_resolved_to_an_absolute_path() -> None:
    """The path that was checked is the one that runs."""
    check(Path(Tool(PYTHON, allowed=allow_only(PYTHON)).path).is_absolute())
    check_equal(Tool("git").path.startswith("/"), True)


def test_an_absolute_path_needs_an_allowed_name(tmp_path: Path) -> None:
    """The base name is checked, not only the folder."""
    script = tmp_path / "evil"
    script.write_text("#!/bin/sh\necho hi\n")
    script.chmod(0o755)
    with pytest.raises(ToolRefusedError, match="not an allowed"):
        Tool(script)
    check_equal(Tool(script, allowed=allow_only(script)).path, str(script))


def test_a_nul_an_empty_and_a_wrong_type_are_refused() -> None:
    """Arguments are non-empty `str` or `Path` without NUL."""
    tool = Tool(PYTHON, allowed=allow_only(PYTHON))
    with pytest.raises(ToolRefusedError, match="NUL"):
        tool.run(["-c", "a\0b"], timeout=5)
    with pytest.raises(ToolRefusedError, match="empty"):
        tool.run(["-c", ""], timeout=5)
    for bad in (b"x", 3, None):
        items: list[Any] = ["-c", bad]
        with pytest.raises(ToolRefusedError, match="neither"):
            tool.run(items, timeout=5)


def test_an_empty_argument_can_be_allowed() -> None:
    """The caller says on purpose that an empty argument is fine."""
    tool = Tool(PYTHON, allowed=allow_only(PYTHON), allow_empty=True)
    done = tool.run(
        ["-c", PRINT_ARGS, ""], timeout=30, capture_output=True, text=True
    )
    check_equal(done.stdout.strip(), "['']")


def test_a_shell_is_refused_and_metacharacters_stay_text(
    tmp_path: Path,
) -> None:
    """Nothing reads the arguments as a shell command."""
    with pytest.raises(ToolRefusedError, match="shell"):
        _run(**{"shell": True})
    with pytest.raises(ToolRefusedError, match="shell"):
        _run(executable="/bin/sh")
    marker = tmp_path / "touched"
    done = _run(f"a; touch {marker}", f"$(touch {marker})", "`id`")
    check_in("touch", done.stdout)
    check(not marker.exists())


def test_the_timeout_is_required_and_kills_the_program() -> None:
    """A run without a timeout fails, and one past it is killed."""
    tool = Tool(PYTHON, allowed=allow_only(PYTHON))
    required = inspect.signature(Tool.run).parameters["timeout"]
    check_equal(required.default, inspect.Parameter.empty)
    with pytest.raises(ToolTimeoutError, match="ran past"):
        tool.run(["-c", "import time; time.sleep(30)"], timeout=0.3)


def test_no_limit_is_a_choice_that_runs_to_the_end() -> None:
    """`NO_LIMIT` runs the program until it ends."""
    done = run_tool(
        [PYTHON, "-c", "print(1)"],
        timeout=NO_LIMIT,
        capture_output=True,
        text=True,
    )
    check_equal(done.returncode, 0)
    check_equal(done.stdout.strip(), "1")


def test_the_secrets_do_not_reach_the_program(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The environment loses what looks like a secret."""
    for name in ("GH_TOKEN", "MY_SECRET", "DB_PASSWORD", "API_KEY", "SSH_X"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("KEPT_VARIABLE", "y")
    done = run_tool(
        [PYTHON, "-c", "import os; print(sorted(os.environ))"],
        timeout=30,
        capture_output=True,
        text=True,
    )
    for name in ("GH_TOKEN", "MY_SECRET", "DB_PASSWORD", "API_KEY", "SSH_X"):
        check_not_in(name, done.stdout)
    check_in("KEPT_VARIABLE", done.stdout)


def test_an_explicit_environment_replaces_everything() -> None:
    """`env=` is the whole environment."""
    done = run_tool(
        [PYTHON, "-c", "import os; print(sorted(os.environ))"],
        timeout=30,
        capture_output=True,
        text=True,
        env={"ONLY": "1"},
    )
    check_in("ONLY", done.stdout)
    check_not_in("PATH", done.stdout)
    check_not_in("GH_TOKEN", clean_environment({"GH_TOKEN": "a", "B": "b"}))


def test_an_external_value_that_starts_with_a_dash_is_refused() -> None:
    """A value from outside cannot be read as an option."""
    with pytest.raises(ToolRefusedError, match="starts with"):
        _run(external=External(("--upload-pack=evil",)))
    done = _run(external=External(("plain", "also")))
    check_equal(done.stdout.strip(), "['plain', 'also']")


def test_an_external_value_goes_after_a_double_dash_when_asked() -> None:
    """With `dashdash` the program reads the values as operands."""
    done = _run("-x", external=External(("-v", "b"), dashdash=True))
    check_equal(done.stdout.strip(), "['-x', '--', '-v', 'b']")


def test_the_result_is_typed_and_check_raises() -> None:
    """The result has the status and the text; `check` raises."""
    done = run_tool(
        [PYTHON, "-c", "import sys; sys.exit(3)"], timeout=30, check=False
    )
    check_equal(done.returncode, 3)
    with pytest.raises(subprocess.CalledProcessError):
        run_tool(
            [PYTHON, "-c", "import sys; sys.exit(3)"], timeout=30, check=True
        )


def test_start_tool_gives_a_process_that_can_be_waited_on() -> None:
    """A long-running program starts through the same checks."""
    with start_tool(
        [PYTHON, "-c", "print('x')"], stdout=subprocess.PIPE, text=True
    ) as process:
        out, _ = process.communicate(timeout=30)
    check_equal(out.strip(), "x")
    with pytest.raises(ToolRefusedError):
        start_tool(["curl", "-s"])
    with pytest.raises(ToolRefusedError, match="empty"):
        start_tool([])


def test_allow_only_names_the_program_that_was_chosen() -> None:
    """A configuration chooses its program; `allow_only` allows it."""
    check_equal(allow_only("/opt/x/bin/gcc"), ("gcc",))
    check_equal(Path(PYTHON).name in allow_only(PYTHON), True)


def test_allow_only_takes_the_name_literally(tmp_path: Path) -> None:
    """Glob characters of a chosen name allow no other program."""
    other = tmp_path / "abc"
    other.write_text("#!/bin/sh\n")
    other.chmod(0o755)
    for pattern in ("a*", "a?c", "[a]bc"):
        with pytest.raises(ToolRefusedError, match="not an allowed"):
            Tool(other, allowed=allow_only(pattern))
    literal = tmp_path / "x[1]"
    literal.write_text("#!/bin/sh\n")
    literal.chmod(0o755)
    check_equal(Tool(literal, allowed=allow_only(literal)).path, str(literal))


def test_a_path_that_climbs_with_dot_dot_is_refused(tmp_path: Path) -> None:
    """An absolute path with `..` is not run, whatever its base name."""
    (tmp_path / "sub").mkdir()
    program = tmp_path / "git"
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    with pytest.raises(ToolRefusedError, match=r"'\.\.'"):
        Tool(f"{tmp_path}/sub/../git")
