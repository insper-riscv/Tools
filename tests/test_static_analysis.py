"""Static quality gate: deptry must be clean.

Runs the same check CI/a human would run by hand, as a real subprocess
invocation against this repo's actual source (not a lint-rule unit
test), so a dependency regression fails `pytest`, not just a
separately-remembered `uv run deptry .` step.

The style and the types (ruff, pyright and the others) follow the
configuration of the organization and are checked by `riscv-tools
check-guides`, which CI runs; a test here would need that copy of the
guides, so it does not repeat them.
"""

import sys
from pathlib import Path

from riscv_tools.process import NO_LIMIT, run_tool

REPO_ROOT = Path(__file__).resolve().parents[1]
# Resolved relative to sys.executable rather than left as a bare name
# on PATH, guarantees we run *this* venv's deptry (the dev-group version
# pinned in pyproject.toml), regardless of what invoked pytest.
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
    """Deptry."""
    _run([_tool("deptry"), "."])
