"""Depura um programa com OpenOCD e GDB, no Spike ou por JTAG."""

from riscv_tools.debug_session.exit_status import program_status
from riscv_tools.debug_session.scripts import (
    DEFAULT_IRLEN,
    Ports,
    gdb_commands,
    openocd_config,
)
from riscv_tools.debug_session.semihosting import write_rust_module
from riscv_tools.debug_session.session import (
    REMOTE_BITBANG,
    SPIKE,
    TARGETS,
    Link,
    Scripts,
    SessionOptions,
    default_spike,
    elf_entry,
    port_in_use,
    run_gdb,
    running,
    spike_debug_command,
    write_scripts,
)
from riscv_tools.debug_session.target import (
    DebugTarget,
    Region,
    from_platform,
    spike_regions,
)

__all__ = [
    "DEFAULT_IRLEN",
    "REMOTE_BITBANG",
    "SPIKE",
    "TARGETS",
    "DebugTarget",
    "Link",
    "Ports",
    "Region",
    "Scripts",
    "SessionOptions",
    "default_spike",
    "elf_entry",
    "from_platform",
    "gdb_commands",
    "openocd_config",
    "port_in_use",
    "program_status",
    "run_gdb",
    "running",
    "spike_debug_command",
    "spike_regions",
    "write_rust_module",
    "write_scripts",
]
