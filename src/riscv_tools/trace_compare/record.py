"""Run a program under Spike and keep its commit log."""

from pathlib import Path

from riscv_tools.spike_exec import SpikeTarget
from riscv_tools.spike_run import SpikeRunResult, run_elf


def record_spike(
    target: SpikeTarget,
    elf_path: Path,
    log_path: Path,
    timeout_s: float = 60.0,
) -> SpikeRunResult:
    """Run elf_path under Spike with the commit log on.

    Parameters
    ----------
    target : SpikeTarget
        The Spike run settings.
    elf_path : Path
        The program.
    log_path : Path
        Where Spike writes the log.
    timeout_s : float, optional
        Seconds to wait for the program to write `tohost`.

    Returns
    -------
    SpikeRunResult
        The verdict of the run; the log is at log_path.
    """
    flags = ("-l", f"--log={log_path}", "--log-commits")
    return run_elf(target, elf_path, timeout_s, extra_args=flags)
