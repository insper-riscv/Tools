"""The GDB script that finds the sources of the generated libraries."""

import json
from pathlib import Path
from typing import Any, cast

from riscv_tools.libs_build.stamp import STAMP

GDBINIT = "gdbinit"
# Os caminhos que a informação de depuração grava, e a pasta do fonte
# que a imagem leva em `<prefixo>/libs-src`. O GDB compara a regra com
# o caminho como foi gravado: relativo (../../src) na picolibc,
# construída em /build/out, e /src/gcc na libgcc que a imagem traz.
DEFAULT_SOURCES = {
    "../../src": "picolibc",
    "/gcc-src/gcc": "gcc",
    "/src/gcc": "gcc",
}


def library_sources(prefix: Path, folder: Path | None) -> dict[str, str]:
    """Map the paths of the debug information to the image's sources.

    Parameters
    ----------
    prefix : Path
        The toolchain folder.
    folder : Path or None
        The cache folder of generated libraries; a `sources` mapping of
        its stamp wins over the default one.

    Returns
    -------
    dict of {str: str}
        The path the debug information records and the one that has the
        sources.
    """
    found = {
        recorded: str(prefix / "libs-src" / name)
        for recorded, name in DEFAULT_SOURCES.items()
    }
    if folder is not None:
        data: Any = json.loads((folder / STAMP).read_text("utf-8"))
        found.update(cast("dict[str, str]", data.get("sources") or {}))
    return found


def write_gdbinit(root: Path, sources: dict[str, str]) -> Path:
    """Write, in the cache, the GDB commands that find the sources.

    The file gathers the paths of every library of the project, so a
    second generation adds its lines to the ones already there.

    Parameters
    ----------
    root : Path
        The cache folder.
    sources : dict of {str: str}
        The recorded path and the path of the sources.

    Returns
    -------
    Path
        The file, for `gdb -x`.
    """
    root.mkdir(parents=True, exist_ok=True)
    path = root / GDBINIT
    old = path.read_text("utf-8").splitlines() if path.is_file() else []
    new = [
        f"set substitute-path {recorded} {real}"
        for recorded, real in sources.items()
    ]
    lines = sorted({line for line in [*old, *new] if line})
    path.write_text("\n".join(lines) + "\n", "utf-8")
    return path
