"""Roda um programa no Spike e guarda o log de commit dele."""

from pathlib import Path

from riscv_tools.spike_exec import SpikeTarget
from riscv_tools.spike_run import SpikeRunResult, run_elf


def record_spike(
    target: SpikeTarget,
    elf_path: Path,
    log_path: Path,
    timeout_s: float = 60.0,
) -> SpikeRunResult:
    """Roda elf_path no Spike com o log de commit ligado.

    Parameters
    ----------
    target : SpikeTarget
        Os ajustes da execução do Spike.
    elf_path : Path
        O programa.
    log_path : Path
        Onde o Spike escreve o log.
    timeout_s : float, optional
        Segundos a esperar o programa escrever `tohost`.

    Returns
    -------
    SpikeRunResult
        O veredito da execução; o log fica em log_path.
    """
    flags = ("-l", f"--log={log_path}", "--log-commits")
    return run_elf(target, elf_path, timeout_s, extra_args=flags)
