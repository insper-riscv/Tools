"""Roda até o fim, no Spike, o ELF de um teste compilado.

O teste sinaliza o veredito pelo HTIF: o crt0.S do projeto consumidor
escreve 1 em tohost para aprovação e 3 para reprovação. O Spike sai com
esse valor deslocado um bit à direita, então 0 é aprovação e qualquer
outro status é reprovação. Não há hardware envolvido, o que faz disto
uma checagem de software rápida para rodar antes de uma suíte em
hardware real ou em simulação.
"""

from dataclasses import dataclass, replace
from pathlib import Path

from riscv_tools.process import ToolTimeoutError
from riscv_tools.spike_exec import (
    SpikeTarget,
    prepared_elf,
    require_spike,
    run_spike,
    spike_command,
    symbol_address,
)


@dataclass(frozen=True)
class SpikeRunResult:
    """Resultado de uma execução do Spike.

    Attributes
    ----------
    passed : bool
        True quando o Spike saiu com status 0 antes do tempo limite.
    exit_code : int or None
        Status de saída do Spike, ou None quando a execução estourou o
        tempo.
    output : str
        Tudo o que o Spike imprimiu (stdout e depois stderr), incluindo
        a própria linha `*** FAILED ***` num teste reprovado.
    """

    passed: bool
    exit_code: int | None
    output: str


def run_elf(
    target: SpikeTarget,
    elf_path: Path,
    timeout_s: float = 60.0,
    extra_args: tuple[str, ...] = (),
) -> SpikeRunResult:
    """Roda elf_path no Spike até escrever tohost ou estourar o tempo.

    Parameters
    ----------
    target : SpikeTarget
        Os ajustes da execução do Spike: binários, ISA, regiões de
        memória e os símbolos de tohost e de entrada.
    elf_path : Path
        ELF de teste compilado a rodar.
    timeout_s : float, optional
        Segundos a esperar antes de declarar o teste travado.
    extra_args : tuple of str, optional
        Argumentos do Spike postos antes do ELF, como os do log de
        commit.

    Returns
    -------
    SpikeRunResult
        O veredito e a saída do Spike.

    Raises
    ------
    RuntimeError
        O símbolo de entrada ou de tohost não está no ELF.
    """
    spike = replace(target, spike_bin=require_spike(target.spike_bin))
    entry_pc = symbol_address(spike.nm_bin, elf_path, spike.entry_symbol)
    with prepared_elf(
        spike.objcopy_bin, spike.nm_bin, elf_path, spike.tohost_symbol
    ) as elf:
        cmd = spike_command(spike, entry_pc, elf, extra_args)
        try:
            proc = run_spike(cmd, timeout_s)
        except ToolTimeoutError:
            return SpikeRunResult(False, None, f"timed out after {timeout_s}s")
    return SpikeRunResult(
        proc.returncode == 0, proc.returncode, proc.stdout + proc.stderr
    )
