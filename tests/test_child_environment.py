"""Quem adiciona variáveis mantém os segredos fora do processo filho."""

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from support import check_equal, check_in, check_not_in

from riscv_tools import display, guides
from riscv_tools.app_api import base
from riscv_tools.jtag import JtagLink, link
from riscv_tools.process import QUICK, run_tool

LEAKABLE = "GITHUB_TOKEN"
LINK = JtagLink("cable", "device")


def _recorder(seen: dict[str, str]) -> Callable[..., Any]:
    """Representa um executor que guarda o ambiente em `seen`."""

    def run(cmd: list[str], **options: Any) -> Any:
        """Registra o ambiente e responde como uma execução sem erro."""
        seen.update(options["env"])
        return subprocess.CompletedProcess(cmd, 0, "VALUE=000001\n", "")

    return run


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Põe um segredo e uma variável inofensiva no ambiente."""
    monkeypatch.setenv(LEAKABLE, "do-not-leak")
    monkeypatch.setenv("LC_KEPT_VARIABLE", "kept")


def _check_clean(env: dict[str, str]) -> None:
    """Confere que o segredo saiu e que o resto permanece."""
    check_not_in(LEAKABLE, env)
    check_equal(env.get("LC_KEPT_VARIABLE"), "kept")


def test_the_tcl_scripts_get_no_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`run_tcl` soma as suas variáveis ao ambiente já limpo."""
    seen: dict[str, str] = {}
    monkeypatch.setattr(link, "run", _recorder(seen))
    link.run_tcl(LINK, "x.tcl")
    _check_clean(seen)
    check_in("RV32_SDRAM_DEBUG_INSTANCE", seen)


def test_the_display_script_gets_no_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O display executa `quartus_stp` sem os segredos."""
    seen: dict[str, str] = {}
    monkeypatch.setattr("riscv_tools.display.core.run_tool", _recorder(seen))
    display.read_display(LINK)
    _check_clean(seen)
    check_in("RV32_DISPLAY_DIGITS", seen)


def test_the_git_queries_of_the_base_get_no_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """O `git`, inclusive no `ls-remote`, nunca vê o token."""
    seen: dict[str, str] = {}
    monkeypatch.setattr(base, "run_tool", _recorder(seen))
    (tmp_path / ".git").mkdir()
    base.commit_of(tmp_path)
    _check_clean(seen)
    check_equal(seen["GIT_TERMINAL_PROMPT"], "0")


def test_the_tools_of_the_guides_get_no_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """O que o `check-guides` executa não vê o token."""
    seen = tmp_path / "env.txt"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("shellcheck", "shfmt"):
        tool = bin_dir / name
        tool.write_text(f"#!/bin/sh\n/usr/bin/env >> {seen}\n")
        tool.chmod(0o755)
    root = tmp_path / "repo"
    run_tool(["git", "init", "-q", str(root)], check=True, timeout=QUICK)
    (root / "a.sh").write_text("echo\n")
    run_tool(["git", "-C", str(root), "add", "-A"], check=True, timeout=QUICK)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    guides.check_guides(root, ["bash"])
    text = seen.read_text()
    check_not_in("do-not-leak", text)
    check_in("LC_KEPT_VARIABLE=kept", text)
