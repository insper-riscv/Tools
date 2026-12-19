"""run_log.start: the log is complete and the tee is waited for."""

import sys
from pathlib import Path

from support import check, check_equal, check_not_in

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
    """Nothing is lost and no process is left behind."""
    done = run_tool(
        [sys.executable, "-X", "dev", "-c", RUN, str(tmp_path)],
        timeout=60,
        capture_output=True,
        text=True,
    )
    check_equal(done.returncode, 0, "status")
    check_not_in("ResourceWarning", done.stdout + done.stderr)
    log = (tmp_path / "logs" / "sim" / "latest.log").read_text()
    check(log.endswith("\nthe last line\n"))
    check(done.stdout.endswith("\nthe last line\n"))
