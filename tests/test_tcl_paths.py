"""Um nome de arquivo dado a um script Tcl nunca é comando."""

import shutil
from pathlib import Path

import pytest
from support import check_false

from riscv_tools.process import NO_LIMIT, run_tool

TCLSH = shutil.which("tclsh")
TCL = Path(__file__).resolve().parents[1] / "src/riscv_tools/jtag/tcl"

# Procedimentos do Quartus trocados por respostas fixas; `status` é o
# byte que os scripts leem como pronto.
DRIVER = """
proc package {args} {}
foreach cmd {open_device device_lock device_virtual_ir_shift
             device_unlock close_device} {
    proc $cmd {args} {}
}
proc device_virtual_dr_shift {args} { return "%s00000000000100" }
set argv [list cable device {*}$env(ARGS)]
source $env(SCRIPT)
"""


@pytest.mark.skipif(TCLSH is None, reason="tclsh not installed")
@pytest.mark.parametrize(
    ("script", "status", "args"),
    [
        ("flash_loader.tcl", "02", "load 0 {|touch ran} 0 0 halt"),
        ("sdram_dbg.tcl", "04", "load 0 {|touch ran}"),
        ("sdram_legacy_control.tcl", "04", "load 0 {|touch ran}"),
        ("sdram_stream.tcl", "04", "streamwrite 0 {|touch ran}"),
        ("sdram_stream.tcl", "04", "streamread 0 1 {|touch ran}"),
    ],
)
def test_a_tcl_path_is_never_a_pipeline(
    tmp_path: Path, script: str, status: str, args: str
) -> None:
    """`open "|command"` rodaria um programa. Caminho segue caminho."""
    driver = tmp_path / "driver.tcl"
    driver.write_text(DRIVER % status, encoding="utf-8")
    run_tool(
        [str(TCLSH), str(driver)],
        cwd=tmp_path,
        env={
            "ARGS": args,
            "SCRIPT": str(TCL / script),
            "PATH": "/usr/bin:/bin",
        },
        check=False,
        capture_output=True,
        timeout=NO_LIMIT,
    )
    check_false((tmp_path / "ran").exists())
