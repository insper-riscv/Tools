"""Acha as fontes de teste de um projeto."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_tools.config_schema import view
from riscv_tools.config_views import SourceDirs


@dataclass(frozen=True)
class CTest:
    """A identidade de um teste C.

    Parameters
    ----------
    name : str
        O nome deste teste.
    march : str
        A string `-march=` deste teste (de compiler.compile_test).
    src : Path
        A fonte deste teste (.c).
    """

    name: str
    march: str
    src: Path


def discover_tests(root: Path, cfg: dict[str, Any]) -> list[Path]:
    """Acha toda fonte de teste em paths.c_dir/paths.asm_dir.

    Cada teste é uma pasta <c_dir|asm_dir>/<name>/ com exatamente um
    `src.c`, `src.cc`, `src.cpp` (C++, veja `toolchain.cxx`) ou `src.S`
    e, nos testes do tipo "memory", um `golden.json` com o mapa esperado
    {endereço de byte: valor do byte}.

    Uma pasta com um arquivo `.off` é pulada, e o conteúdo do arquivo é
    impresso como motivo. Use-o num teste que nunca vai construir ou
    rodar neste alvo, não para calar um teste que deveria funcionar.

    Parameters
    ----------
    root : Path
        O diretório raiz do projeto que consome.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto. Usa paths.c_dir e
        paths.asm_dir.

    Returns
    -------
    list of Path
        Todo `src.c`, `src.cc`, `src.cpp` e `src.S` achado (menos as
        pastas `.off`), ordenado por nome de teste (o da pasta pai). Os
        nomes de pasta precisam ser únicos entre c_dir e asm_dir.
    """
    folders = view(cfg, "paths", SourceDirs)
    c_dir = root / folders.c_dir
    asm_dir = root / folders.asm_dir
    sources = [
        *c_dir.glob("*/src.c"),
        *c_dir.glob("*/src.cc"),
        *c_dir.glob("*/src.cpp"),
        *asm_dir.glob("*/src.S"),
    ]

    kept: list[Path] = []
    for src in sources:
        off_marker = src.parent / ".off"
        if off_marker.is_file():
            reason = off_marker.read_text().strip()
            suffix = f": {reason}" if reason else ""
            print(f"Skipping {src.parent.name} (.off present){suffix}")
            continue
        kept.append(src)

    return sorted(kept, key=lambda p: p.parent.name)
