"""O script do GDB que acha os fontes das bibliotecas geradas."""

import json
import tempfile
from pathlib import Path
from typing import Any, cast

from riscv_tools.libs_build.cache import Cache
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
    """Mapeia os caminhos da depuração para os fontes da imagem.

    Parameters
    ----------
    prefix : Path
        A pasta da toolchain.
    folder : Path or None
        A pasta do cache com as bibliotecas geradas. O mapeamento
        `sources` do carimbo dela prevalece sobre o padrão.

    Returns
    -------
    dict of {str: str}
        O caminho que a informação de depuração registra e o que tem os
        fontes.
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
    """Escreve, no cache, os comandos do GDB que acham os fontes.

    O arquivo reúne os caminhos de todas as bibliotecas do projeto, de
    modo que uma segunda geração acrescenta suas linhas às que já estão
    lá.

    Parameters
    ----------
    root : Path
        A pasta do cache.
    sources : dict of {str: str}
        O caminho registrado e o caminho dos fontes.

    Returns
    -------
    Path
        O arquivo, para `gdb -x`.
    """
    path = root / GDBINIT
    new = [
        f"set substitute-path {recorded} {real}"
        for recorded, real in sources.items()
    ]
    # A trava é própria do arquivo: as das chaves não se excluem.
    with Cache(root).locked(GDBINIT):
        old = path.read_text("utf-8").splitlines() if path.is_file() else []
        lines = sorted({line for line in [*old, *new] if line})
        _replace(path, "\n".join(lines) + "\n")
    return path


def _replace(path: Path, text: str) -> None:
    """Grava um arquivo ao lado do antigo e o põe no lugar."""
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=".tmp-", delete=False
    ) as stream:
        stream.write(text)
    staged = Path(stream.name)
    staged.chmod(0o644)
    staged.replace(path)
