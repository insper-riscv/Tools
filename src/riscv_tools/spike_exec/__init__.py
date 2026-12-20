"""Monta e lança execuções do Spike: checagem, ELF, linha de comando."""

from riscv_tools.spike_exec.core import (
    SpikeTarget,
    nm_listing,
    prepared_elf,
    require_spike,
    run_spike,
    spike_command,
    symbol_address,
)

__all__ = [
    "SpikeTarget",
    "nm_listing",
    "prepared_elf",
    "require_spike",
    "run_spike",
    "spike_command",
    "symbol_address",
]
