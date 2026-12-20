"""Prepara o que uma simulação tira da seção `sim:`.

Os comandos `sim` e `certify` rodam o mesmo toplevel, então os dois
pegam daqui as fontes, as bibliotecas, as flags do GHDL, os arquivos de
execução e o ambiente.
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
    """O design de uma simulação, resolvido uma vez para os testes."""

    vhdl_sources: list[str]
    libraries_dir: Path | None
    declared: set[str] | None


class SimSettings(TypedDict):
    """Os ajustes de `run_test` que `sim:` dá para um teste."""

    ghdl_flags: list[str]
    run_files: dict[str, Path]
    extra_env: dict[str, str]


def sim_inputs(
    sim_cfg: dict[str, Any], root: Path, work_dir: Path
) -> SimInputs:
    """Resolve as fontes e analisa as bibliotecas de `sim:`.

    Parameters
    ----------
    sim_cfg : dict of {str: Any}
        A seção `sim` do config.
    root : Path
        A raiz do projeto, contra a qual as fontes relativas são
        resolvidas.
    work_dir : Path
        Para onde vão o `config_pkg` do perfil e as bibliotecas.

    Returns
    -------
    SimInputs
        As fontes VHDL em ordem, o diretório das bibliotecas analisadas
        (None se não houver) e os generics do toplevel.
    """
    # `root / <caminho absoluto>` é o próprio caminho absoluto, então
    # uma variável que expande para um (por exemplo o diretório de
    # instalação do Quartus) é expandida primeiro.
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
    """Preenche os nomes de imagem de um modelo; o resto passa igual."""
    return value.format(**names) if isinstance(value, str) else value


def sim_settings(
    sim_cfg: dict[str, Any], names: Mapping[str, str]
) -> SimSettings:
    """Preenche flags, arquivos de execução e ambiente de `sim:`.

    Parameters
    ----------
    sim_cfg : dict of {str: Any}
        A seção `sim` do config.
    names : mapping of {str: str}
        O valor de cada nome de imagem dos modelos; "" para uma imagem
        que a execução não escreve.

    Returns
    -------
    SimSettings
        `sim.ghdl_flags`, `sim.run_files` e `sim.env`.

    Raises
    ------
    ValueError
        Um arquivo de execução pede uma imagem que a execução não
        escreve.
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
    """Analisa as bibliotecas VHDL extras, se `sim:` tiver alguma."""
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
