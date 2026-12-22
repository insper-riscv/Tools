"""run_log.start: o log fica completo e o tee é esperado."""

import sys
from pathlib import Path

from riscv_tools.process import run_tool

# Roda num processo à parte: o start redireciona a saída do processo.
RUN = (
    "import sys\n"
    "from pathlib import Path\n"
    "from riscv_tools import run_log\n"
    "run_log.start(Path(sys.argv[1]), 'sim')\n"
    "print('x' * 200000)\n"
    "print('the last line')\n"
)


def test_the_tee_is_waited_for_at_exit(tmp_path: Path) -> None:
    """Nada se perde e nenhum processo fica para trás."""
    done = run_tool(
        [sys.executable, "-X", "dev", "-c", RUN, str(tmp_path)],
        timeout=60,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, "status"
    assert "ResourceWarning" not in done.stdout + done.stderr
    log = (tmp_path / "logs" / "sim" / "latest.log").read_text()
    assert log.endswith("\nthe last line\n")
    assert done.stdout.endswith("\nthe last line\n")
