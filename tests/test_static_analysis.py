"""Portão estático de qualidade, em que o deptry tem de sair limpo.

Roda a mesma conferência que o CI ou uma pessoa rodaria à mão, num
subprocesso real sobre o código deste repositório, e não num teste
unitário de regra. Assim uma regressão de dependência reprova o
`pytest`, e não só um passo `uv run deptry .` lembrado à parte.

O estilo e os tipos (ruff, pyright e os outros) seguem a configuração da
organização e são conferidos pelo `riscv-tools check-guides`, que o CI
roda. Um teste aqui precisaria dessa cópia dos guias, e por isso não os
repete.
"""

import sys
from pathlib import Path

from riscv_tools.process import NO_LIMIT, run_tool

REPO_ROOT = Path(__file__).resolve().parents[1]
# Resolvido a partir do sys.executable, e não como nome solto no PATH.
# Assim roda o deptry *deste* venv (a versão do grupo dev fixada no
# pyproject.toml), seja quem for que chamou o pytest.
_BIN_DIR = Path(sys.executable).parent


def _tool(name: str) -> str:
    path = _BIN_DIR / name
    return str(path) if path.is_file() else name


def _run(cmd: list[str]) -> None:
    proc = run_tool(
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=NO_LIMIT,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"{' '.join(cmd)} failed (exit {proc.returncode}):\n"
            f"{proc.stdout}{proc.stderr}"
        )


def test_deptry() -> None:
    """O deptry sai limpo."""
    _run([_tool("deptry"), "."])
