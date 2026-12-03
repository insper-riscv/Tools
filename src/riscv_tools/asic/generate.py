"""Write the files an ASIC flow takes: top, SDC, sources and macros."""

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
    """What `generate_files` wrote.

    Parameters
    ----------
    files : dict of {str: Path}
        `top`, `sdc`, `sources` and `macros`.
    sources : tuple of str
        The VHDL files of the design, from the workspace root.
    macros : tuple of Macro
        The macros of the design.
    """

    files: dict[str, Path]
    sources: tuple[str, ...]
    macros: tuple[Macro, ...]


def map_package(design: AsicDesign) -> str:
    """Give the text of the package of the memory map of a design."""
    rendered = memory_map.render_all(design.platform_file, design.root)
    wanted = f"{design.top.package}.vhd"
    for path, text in rendered.items():
        if path.name == wanted:
            return text
    raise ValueError(f"the platform does not generate {wanted}")


def design_sources(design: AsicDesign) -> tuple[str, ...]:
    """List the files synthesis takes, with the ASIC components."""
    return tuple(ordered_sources(design.root, [design.component], ASIC))


def generate_files(design: AsicDesign, out: Path) -> Generated:
    """Write the top into the platform and the other files into `out`.

    Parameters
    ----------
    design : AsicDesign
        The design.
    out : Path
        Folder of the SDC, the list of sources and the manifest of
        macros.

    Returns
    -------
    Generated
        What was written.

    Raises
    ------
    ValueError
        If the platform cannot be rendered or `paths.yaml` does not
        list the top.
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
