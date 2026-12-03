"""Which VHDL files a simulation analyzes."""

from pathlib import Path
from typing import Any

from riscv_tools.sources import ordered_sources


def sim_sources(sim_cfg: dict[str, Any], root: Path) -> list[str]:
    """List the sources of a simulation, from the root.

    Parameters
    ----------
    sim_cfg : dict of {str: Any}
        The `sim` section of the config.
    root : Path
        The project root.

    Returns
    -------
    list of str
        The closure of `sim.targets` when it has any, in the variant
        of `sim.variant`, else `sim.vhdl_sources` as written.

    Raises
    ------
    SourcesError
        If a target is not declared.
    """
    listed: list[Any] = sim_cfg.get("targets") or []
    targets = [str(name) for name in listed]
    if targets:
        return ordered_sources(root, targets, str(sim_cfg.get("variant", "")))
    return [str(path) for path in sim_cfg["vhdl_sources"]]
