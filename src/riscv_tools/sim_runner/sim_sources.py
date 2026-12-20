"""Quais arquivos VHDL uma simulação analisa."""

from pathlib import Path
from typing import Any

from riscv_tools.sources import ordered_sources


def sim_sources(sim_cfg: dict[str, Any], root: Path) -> list[str]:
    """Lista as fontes de uma simulação, a partir da raiz.

    Parameters
    ----------
    sim_cfg : dict of {str: Any}
        A seção `sim` do config.
    root : Path
        A raiz do projeto.

    Returns
    -------
    list of str
        O fecho de `sim.targets` quando houver algum, na variante de
        `sim.variant`, senão `sim.vhdl_sources` como escrito.

    Raises
    ------
    SourcesError
        Se um alvo não for declarado.
    """
    listed: list[Any] = sim_cfg.get("targets") or []
    targets = [str(name) for name in listed]
    if targets:
        return ordered_sources(root, targets, str(sim_cfg.get("variant", "")))
    return [str(path) for path in sim_cfg["vhdl_sources"]]
