"""Run one test on the programmed board and reprogram it."""

import time
from pathlib import Path
from typing import Any

from riscv_tools import (
    board_generate,
    htif,
    instruction_images,
    quartus_program,
    rom_writer,
)
from riscv_tools.jtag import JtagLink


def run_test_via_jtag(
    cfg: dict[str, Any], link: JtagLink, entry: dict[str, Any], root: Path
) -> int | None:
    """Load the instructions of entry, restart the core, poll tohost.

    The restart is the pulse of the restart flag or, with the
    instruction memory loader (quartus.instr_write_method), the release
    of the core. It works on the already-programmed board and polls up
    to entry's timeout_s.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config (see settings.load_config): uses
        quartus.instr_mem_instances/data_mem_instance/
        poll_interval_seconds and memory.data_base/fromhost_addr/
        tohost_addr.
    link : JtagLink
        Which JTAG cable/chip to use.
    entry : dict of {str: Any}
        One manifest entry (from compile --emit mif): uses "mif"
        (path, relative to root) and "timeout_s".
    root : Path
        The consuming project's root directory, entry["mif"] is
        relative to this.

    Returns
    -------
    int or None
        The tohost low word (1 for a pass, (code << 1) | 1 for a
        failure) once the test signals completion, or None if
        entry["timeout_s"] elapses first.
    """
    # The core is parked after the previous test: clear its tohost
    # first, so the host never mistakes that test's result for this
    # one's.
    htif.clear_tohost_configured(link, cfg)
    # The instruction memory loader restarts the core by itself (from
    # the boot memory, which clears tohost again); the other method
    # needs the pulse.
    if not rom_writer.write_rom_configured(
        link, cfg, root / entry["mif"], root
    ):
        htif.pulse_fromhost_configured(link, cfg)

    poll_s = cfg["quartus"]["poll_interval_seconds"]
    deadline = time.monotonic() + entry["timeout_s"]
    while time.monotonic() < deadline:
        value = htif.read_tohost_configured(link, cfg)
        if htif.is_done(value):
            return value
        time.sleep(poll_s)
    return None


def reconfigure_with_rom(
    cfg: dict[str, Any], link: JtagLink, project_dir: Path, mif_path: Path
) -> None:
    """Recompile with an instruction image baked in and program it.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config; uses its `quartus` section.
    link : JtagLink
        Which JTAG cable/chip to program.
    project_dir : Path
        Path to the Quartus project directory.
    mif_path : Path
        The .mif to initialize the instruction memory with.

    Raises
    ------
    subprocess.CalledProcessError
        The Quartus compile or the programming failed.
    """
    quartus_program.full_reconfigure(
        project=quartus_program.QuartusProject(
            hardware_name=link.hardware_name,
            project_dir=project_dir,
            project_name=cfg["quartus"]["project_name"],
            sof_file=cfg["quartus"]["sof_file"],
            stale_cache_dirs=cfg["quartus"]["stale_cache_dirs"],
        ),
        rom=quartus_program.MifInit(
            target=cfg["quartus"]["instr_mif_target"],
            path=mif_path,
            emulated=tuple(instruction_images.emulated_of(cfg)),
            origin=int(cfg.get("memory", {}).get("instr_origin") or 0),
        ),
    )


def full_reconfigure_entry(
    cfg: dict[str, Any],
    link: JtagLink,
    entry: dict[str, Any],
    root: Path,
    project_dir: Path,
) -> None:
    """Pull the arguments of full_reconfigure out of cfg/entry.

    They are the arguments of quartus_program.full_reconfigure.

    Thin adapter so callers don't have to.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config: uses
        quartus.project_name/sof_file/instr_mif_target/
        stale_cache_dirs.
    link : JtagLink
        Which JTAG cable/chip to program.
    entry : dict of {str: Any}
        One manifest entry: uses "mif" (path, relative to root) as
        the instruction memory content to bake in.
    root : Path
        The consuming project's root directory, entry["mif"] is
        relative to this.
    project_dir : Path
        Path to the Quartus project directory.

    Returns
    -------
    None
    """
    generate = cfg["quartus"].get("generate")
    if generate:
        board_generate.build(
            board_generate.request_from_config(root, generate)
        )
    reconfigure_with_rom(cfg, link, project_dir, root / entry["mif"])
