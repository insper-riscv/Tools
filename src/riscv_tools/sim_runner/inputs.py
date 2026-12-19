"""Prepare what a simulation takes from the `sim:` section.

The `sim` and the `certify` commands run the same toplevel, so both
take the sources, the libraries, the GHDL flags, the run files and the
environment from here.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

from riscv_tools.sim_runner.config_pkg import with_profile_config_pkg
from riscv_tools.sim_runner.generics import declared_generics
from riscv_tools.sim_runner.libraries import build_libraries, expand_env
from riscv_tools.sim_runner.sim_sources import sim_sources


@dataclass(frozen=True)
class SimInputs:
    """The design of a simulation, resolved once for every test."""

    vhdl_sources: list[str]
    libraries_dir: Path | None
    declared: set[str] | None


class SimSettings(TypedDict):
    """The settings of `run_test` that `sim:` gives for one test."""

    ghdl_flags: list[str]
    run_files: dict[str, Path]
    extra_env: dict[str, str]


def sim_inputs(
    sim_cfg: dict[str, Any], root: Path, work_dir: Path
) -> SimInputs:
    """Resolve the sources and analyze the libraries of `sim:`.

    Parameters
    ----------
    sim_cfg : dict of {str: Any}
        The `sim` section of the config.
    root : Path
        The project root that relative sources resolve against.
    work_dir : Path
        Where the profile `config_pkg` and the libraries go.

    Returns
    -------
    SimInputs
        The VHDL sources in order, the directory of the analyzed
        libraries (None without any) and the generics of the toplevel.
    """
    # `root / <absolute path>` is that absolute path, so a variable that
    # expands to one (e.g. Quartus' install directory) is expanded
    # first.
    vhdl_sources = with_profile_config_pkg(
        [str(root / expand_env(src)) for src in sim_sources(sim_cfg, root)],
        sim_cfg.get("config_pkg", ""),
        work_dir / "config_pkg",
    )
    return SimInputs(
        vhdl_sources=vhdl_sources,
        libraries_dir=_libraries(sim_cfg, root, work_dir),
        declared=declared_generics(vhdl_sources, str(sim_cfg["toplevel"])),
    )


def fill_template(value: Any, names: Mapping[str, str]) -> Any:
    """Fill the image names of a template; other values pass as is."""
    return value.format(**names) if isinstance(value, str) else value


def sim_settings(
    sim_cfg: dict[str, Any], names: Mapping[str, str]
) -> SimSettings:
    """Fill the flags, the run files and the environment of `sim:`.

    Parameters
    ----------
    sim_cfg : dict of {str: Any}
        The `sim` section of the config.
    names : mapping of {str: str}
        The value of each image name of the templates; "" for an image
        that the run does not write.

    Returns
    -------
    SimSettings
        `sim.ghdl_flags`, `sim.run_files` and `sim.env`.

    Raises
    ------
    ValueError
        A run file asks for an image that the run does not write.
    """
    run_files: dict[str, Path] = {}
    files: dict[str, Any] = sim_cfg.get("run_files") or {}
    env: dict[str, Any] = sim_cfg.get("env") or {}
    for name, template in files.items():
        source = str(fill_template(template, names))
        if not source:
            raise ValueError(
                f"sim.run_files {name}: this run does not write the image "
                f"{template}"
            )
        run_files[name] = Path(source)
    return SimSettings(
        ghdl_flags=list(sim_cfg.get("ghdl_flags") or []),
        run_files=run_files,
        extra_env={
            key: str(fill_template(value, names)) for key, value in env.items()
        },
    )


def _libraries(
    sim_cfg: dict[str, Any], root: Path, work_dir: Path
) -> Path | None:
    """Analyze the extra VHDL libraries, if `sim:` has any."""
    if not sim_cfg.get("libraries"):
        return None
    libraries_dir = work_dir / "libraries"
    build_libraries(
        {
            name: [str(root / expand_env(src)) for src in files]
            for name, files in sim_cfg["libraries"].items()
        },
        sim_cfg["ghdl_std"],
        list(sim_cfg.get("ghdl_flags") or []),
        libraries_dir,
    )
    return libraries_dir
