"""O que a E-Trace e a N-Trace têm em comum."""

from riscv_tools.trace_common.control import Bus, OpenOcdBus, TraceControl
from riscv_tools.trace_common.events import (
    Context,
    DataAccess,
    Event,
    Lost,
    Retired,
    Trap,
)
from riscv_tools.trace_common.instruction import Instruction, Kind, decode
from riscv_tools.trace_common.lines import Location, locate
from riscv_tools.trace_common.program import Program, load_program
from riscv_tools.trace_common.settings import TraceSettings, load_settings

__all__ = [
    "Bus",
    "Context",
    "DataAccess",
    "Event",
    "Instruction",
    "Kind",
    "Location",
    "Lost",
    "OpenOcdBus",
    "Program",
    "Retired",
    "TraceControl",
    "TraceSettings",
    "Trap",
    "decode",
    "load_program",
    "load_settings",
    "locate",
]
