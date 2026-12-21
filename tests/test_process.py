"""As garantias do `Tool`, o único lugar que inicia um subprocesso."""

import inspect
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_in, check_not_in

from riscv_tools.process import (
    NO_LIMIT,
    TRUSTED_DIRS_VAR,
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
    """Roda o interpretador com um programa e alguns argumentos."""
    return run_tool(
        [PYTHON, "-c", PRINT_ARGS, *args],
        timeout=30,
        capture_output=True,
        text=True,
        **options,
    )


def test_a_name_outside_the_list_is_refused() -> None:
    """Só rodam os nomes que o chamador permite."""
    with pytest.raises(ToolRefusedError, match="not an allowed"):
        Tool("curl")
    with pytest.raises(ToolRefusedError, match="not an allowed"):
        run_tool(["ls", "."], timeout=NO_LIMIT, allowed=["git"])


def test_a_relative_or_empty_name_is_refused() -> None:
    """Um caminho que depende da pasta nunca roda."""
    for name in ("./git", "bin/git", "../git"):
        with pytest.raises(ToolRefusedError, match="relative"):
            Tool(name, allowed=["git"])
    with pytest.raises(ToolRefusedError):
        Tool("", allowed=["*"])


def test_a_program_that_is_not_there_is_refused() -> None:
    """Um nome que o `which` não acha é erro, não palpite."""
    with pytest.raises(ToolRefusedError, match="not found"):
        Tool("no-such-program-here", allowed=["no-such-*"])


def test_the_program_is_resolved_to_an_absolute_path() -> None:
    """O caminho conferido é o que roda."""
    check(Path(Tool(PYTHON, allowed=allow_only(PYTHON)).path).is_absolute())
    check_equal(Tool("git").path.startswith("/"), True)


def test_an_absolute_path_needs_an_allowed_name(tmp_path: Path) -> None:
    """O nome do arquivo é conferido, não só a pasta."""
    script = tmp_path / "evil"
    script.write_text("#!/bin/sh\necho hi\n")
    script.chmod(0o755)
    with pytest.raises(ToolRefusedError, match="not an allowed"):
        Tool(script)
    check_equal(Tool(script, allowed=allow_only(script)).path, str(script))


def test_a_nul_an_empty_and_a_wrong_type_are_refused() -> None:
    """Argumentos são `str` ou `Path` não vazios e sem NUL."""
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
    """O chamador diz de propósito que argumento vazio pode."""
    tool = Tool(PYTHON, allowed=allow_only(PYTHON), allow_empty=True)
    done = tool.run(
        ["-c", PRINT_ARGS, ""], timeout=30, capture_output=True, text=True
    )
    check_equal(done.stdout.strip(), "['']")


def test_a_shell_is_refused_and_metacharacters_stay_text(
    tmp_path: Path,
) -> None:
    """Nada lê os argumentos como comando de shell."""
    with pytest.raises(ToolRefusedError, match="shell"):
        _run(**{"shell": True})
    with pytest.raises(ToolRefusedError, match="shell"):
        _run(executable="/bin/sh")
    marker = tmp_path / "touched"
    done = _run(f"a; touch {marker}", f"$(touch {marker})", "`id`")
    check_in("touch", done.stdout)
    check(not marker.exists())


def test_the_timeout_is_required_and_kills_the_program() -> None:
    """Execução sem timeout falha, e a que passa dele é morta."""
    tool = Tool(PYTHON, allowed=allow_only(PYTHON))
    required = inspect.signature(Tool.run).parameters["timeout"]
    check_equal(required.default, inspect.Parameter.empty)
    with pytest.raises(ToolTimeoutError, match="ran past"):
        tool.run(["-c", "import time; time.sleep(30)"], timeout=0.3)


def test_no_limit_is_a_choice_that_runs_to_the_end() -> None:
    """`NO_LIMIT` roda o programa até ele terminar."""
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
    """O ambiente perde o que parece segredo."""
    for name in ("GH_TOKEN", "MY_SECRET", "DB_PASSWORD", "API_KEY", "SSH_X"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("LC_KEPT_VARIABLE", "y")
    done = run_tool(
        [PYTHON, "-c", "import os; print(sorted(os.environ))"],
        timeout=30,
        capture_output=True,
        text=True,
    )
    for name in ("GH_TOKEN", "MY_SECRET", "DB_PASSWORD", "API_KEY", "SSH_X"):
        check_not_in(name, done.stdout)
    check_in("LC_KEPT_VARIABLE", done.stdout)


def test_an_explicit_environment_replaces_everything() -> None:
    """`env=` é o ambiente inteiro."""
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


def test_only_the_variables_the_tools_need_are_passed() -> None:
    """O ambiente é lista de permissão e a de segredos ainda vale."""
    base = {
        "PATH": "/usr/bin",
        "LANG": "C",
        "QUARTUS_ROOTDIR": "/opt/q",
        "DOCKER_HOST": "unix:///x",
        "DOCKER_AUTH_CONFIG": "{}",
        "NETRC": "/home/u/.netrc",
        "MY_CREDENTIAL": "c",
        "AWS_ACCESS_KEY_ID": "k",
        "UV_PUBLISH_TOKEN": "t",
        "UNRELATED": "u",
    }
    check_equal(
        sorted(clean_environment(base)),
        ["DOCKER_HOST", "LANG", "PATH", "QUARTUS_ROOTDIR"],
    )


def test_a_program_outside_the_trusted_directories_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Um `git` absoluto em outra pasta não passa pelo nome."""
    fake = tmp_path / "git"
    fake.write_text("#!/bin/sh\necho hi\n")
    fake.chmod(0o755)
    monkeypatch.delenv(TRUSTED_DIRS_VAR)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with pytest.raises(ToolRefusedError, match="trusted directory"):
        Tool(fake)
    monkeypatch.setenv(TRUSTED_DIRS_VAR, str(tmp_path))
    check_equal(Tool(fake).path, str(fake))


def test_a_relative_path_entry_does_not_make_a_program_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uma entrada relativa do `PATH` não é pasta confiável."""
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin" / "git"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.delenv(TRUSTED_DIRS_VAR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "bin")
    with pytest.raises(ToolRefusedError, match="trusted directory"):
        Tool("git")


def test_an_external_value_that_starts_with_a_dash_is_refused() -> None:
    """Um valor de fora não pode ser lido como opção."""
    with pytest.raises(ToolRefusedError, match="starts with"):
        _run(external=External(("--upload-pack=evil",)))
    done = _run(external=External(("plain", "also")))
    check_equal(done.stdout.strip(), "['plain', 'also']")


def test_an_external_value_goes_after_a_double_dash_when_asked() -> None:
    """Com `dashdash` o programa lê os valores como operandos."""
    done = _run("-x", external=External(("-v", "b"), dashdash=True))
    check_equal(done.stdout.strip(), "['-x', '--', '-v', 'b']")


def test_the_result_is_typed_and_check_raises() -> None:
    """O resultado tem o status e o texto. `check` levanta erro."""
    done = run_tool(
        [PYTHON, "-c", "import sys; sys.exit(3)"], timeout=30, check=False
    )
    check_equal(done.returncode, 3)
    with pytest.raises(subprocess.CalledProcessError):
        run_tool(
            [PYTHON, "-c", "import sys; sys.exit(3)"], timeout=30, check=True
        )


def test_start_tool_gives_a_process_that_can_be_waited_on() -> None:
    """Um programa de longa duração começa pelas mesmas conferências."""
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
    """A configuração escolhe o programa, e `allow_only` o permite."""
    check_equal(allow_only("/opt/x/bin/gcc"), ("gcc",))
    check_equal(Path(PYTHON).name in allow_only(PYTHON), True)


def test_allow_only_takes_the_name_literally(tmp_path: Path) -> None:
    """Caracteres de glob num nome não permitem outro programa."""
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
    """Caminho absoluto com `..` não roda, seja qual for o nome."""
    (tmp_path / "sub").mkdir()
    program = tmp_path / "git"
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    with pytest.raises(ToolRefusedError, match=r"'\.\.'"):
        Tool(f"{tmp_path}/sub/../git")
