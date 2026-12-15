"""Defaults for writing an instruction memory image over JTAG."""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "quartus": {
        # Instance index/indices Quartus' In-System Memory Content
        # Editor assigns to the ROM debug tap(s), in declaration order
        # in the project. [0] is the common case (a single instruction
        # memory instantiated first), a project with more than one
        # physical instruction memory copy (see rom_writer.write_rom's
        # docstring) lists every one here, in the order they must all be
        # kept in sync.
        "instr_mem_instances": [0],
        # How the instruction memory image is written: "mem_edit" (the
        # In-System Memory Content Editor, one write per instance above)
        # or "jtag_loader" (the instruction memory loader of the Memory
        # repository: a single copy, written with the core halted, which
        # restarts from the boot memory by itself). "nor_program" (NOR
        # bank), "sdram_debug" (instruction memory in the SDRAM, written
        # by its debug port).
        "instr_write_method": "mem_edit",
    },
    "memory": {
        # instruction memory depth (in words), project-specific.
        # Used to validate/format a program's .mif before writing it.
        "instr_words": None,
    },
}
