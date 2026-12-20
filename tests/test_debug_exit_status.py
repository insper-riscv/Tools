"""O status do programa lido do log do OpenOCD."""

from pathlib import Path

import pytest
from support import check_equal

from riscv_tools.debug_session import program_status

_LINE = "semihosting: *** application exited {} ***\n"


@pytest.mark.parametrize(
    ("log", "status"),
    [
        ("Info : nothing else\n", None),
        (_LINE.format("normally"), 0),
        (_LINE.format("with 3"), 3),
        (_LINE.format("with 256"), 1),
        (_LINE.format("with -1"), 1),
        (_LINE.format("with error"), 1),
        ("semihosting: application exception 0x20023\n", 1),
        (_LINE.format("with 3") + _LINE.format("normally"), 0),
    ],
)
def test_the_last_report_gives_the_status(
    tmp_path: Path, log: str, status: int | None
) -> None:
    """Cada mensagem de saída vira um status de processo."""
    path = tmp_path / "openocd.log"
    path.write_text(log, encoding="utf-8")
    check_equal(program_status(path), status)


def test_a_missing_log_has_no_status(tmp_path: Path) -> None:
    """Sem log não há status."""
    check_equal(program_status(tmp_path / "openocd.log"), None)
