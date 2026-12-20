"""Recompilação completa + quartus_pgm, o caminho lento do bitstream."""

from riscv_tools.quartus_program.core import (
    CompileOptions,
    MifInit,
    QuartusProject,
    compile_command,
    full_reconfigure,
    parse_generics,
    program_only,
)

__all__ = [
    "CompileOptions",
    "MifInit",
    "QuartusProject",
    "compile_command",
    "full_reconfigure",
    "parse_generics",
    "program_only",
]
