"""Escreve o top, o SDC, as fontes e as macros de um fluxo ASIC."""

import json
from dataclasses import dataclass
from pathlib import Path

from riscv_tools import memory_map
from riscv_tools.asic.macros import Macro, declared_macros
from riscv_tools.asic.sdc import sdc_text
from riscv_tools.new_project.asic_design import AsicDesign
from riscv_tools.new_project.spec import ASIC
from riscv_tools.sources import ordered_sources
from riscv_tools.top_generator.asic import render_asic_top


@dataclass(frozen=True)
class Generated:
    """O que `generate_files` escreveu.

    Parameters
    ----------
    files : dict of {str: Path}
        `top`, `sdc`, `sources` e `macros`.
    sources : tuple of str
        Os arquivos VHDL do projeto, a partir da raiz do workspace.
    macros : tuple of Macro
        As macros do projeto.
    """

    files: dict[str, Path]
    sources: tuple[str, ...]
    macros: tuple[Macro, ...]


def map_package(design: AsicDesign) -> str:
    """Devolve o texto do pacote do mapa de memória de um projeto."""
    rendered = memory_map.render_all(
        design.platform_file, design.root, design.overrides
    )
    wanted = f"{design.top.package}.vhd"
    for path, text in rendered.items():
        if path.name == wanted:
            return text
    raise ValueError(f"the platform does not generate {wanted}")


def design_sources(design: AsicDesign) -> tuple[str, ...]:
    """Lista os arquivos da síntese, com os componentes ASIC."""
    return tuple(ordered_sources(design.root, [design.component], ASIC))


def generate_files(design: AsicDesign, out: Path) -> Generated:
    """Escreve o top na plataforma e os demais arquivos em `out`.

    Parameters
    ----------
    design : AsicDesign
        O projeto.
    out : Path
        Pasta do SDC, da lista de fontes e do manifesto de macros.

    Returns
    -------
    Generated
        O que foi escrito.

    Raises
    ------
    ValueError
        Se a plataforma não puder ser renderizada ou o `paths.yaml` não
        listar o top.
    """
    macros = declared_macros(design, map_package(design))
    top = design.top_file
    top.write_text(render_asic_top(design.top), encoding="utf-8")
    sources = design_sources(design)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "top": top,
        "sdc": out / f"{design.top.entity}.sdc",
        "sources": out / "sources.txt",
        "macros": out / "macros.json",
    }
    files["sdc"].write_text(sdc_text(design), encoding="utf-8")
    files["sources"].write_text("\n".join(sources) + "\n", encoding="utf-8")
    manifest = {
        "top": design.top.entity,
        "macros": [macro.as_json() for macro in macros],
    }
    files["macros"].write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return Generated(files, sources, macros)
