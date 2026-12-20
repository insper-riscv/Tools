"""Lê os commits da imagem, que entram na chave do cache."""

import os
import shutil
from pathlib import Path

from riscv_tools.libs_build.key import LibsBuildError

GCC_TAG = ".tag"
PICOLIBC_TAG = ".picolibc.tag"
# Marca a imagem que só traz a libgcc e os crt da variante padrão.
LIBGCC_ROOT_ONLY = ".libgcc-root-only"


def toolchain_prefix(gcc: str) -> Path:
    """Acha a pasta sob a qual um driver do GCC está instalado.

    Parameters
    ----------
    gcc : str
        O driver, por nome ou caminho.

    Returns
    -------
    Path
        A pasta acima da `bin` do driver.

    Raises
    ------
    LibsBuildError
        O driver não é achado.
    """
    found = shutil.which(gcc)
    if found is None:
        raise LibsBuildError(f"{gcc} was not found")
    return Path(found).resolve().parent.parent


def _commit_of(prefix: Path, name: str) -> str:
    """Lê o commit na primeira linha de um arquivo de tag.

    Parameters
    ----------
    prefix : Path
        A pasta da toolchain.
    name : str
        O nome do arquivo sob ela.

    Returns
    -------
    str
        O commit.

    Raises
    ------
    LibsBuildError
        O arquivo falta ou a primeira linha dele está vazia.
    """
    path = prefix / name
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise LibsBuildError(f"{path}: {error.strerror}") from error
    if not lines or not lines[0].strip():
        raise LibsBuildError(f"{path} has no commit on its first line")
    return lines[0].strip()


def image_commits(prefix: Path) -> tuple[str, str]:
    """Lê os commits a partir dos quais a imagem foi construída.

    Parameters
    ----------
    prefix : Path
        A pasta da toolchain, como `riscv-foundation/riscv32-elf`.

    Returns
    -------
    tuple of (str, str)
        O commit da picolibc e o da toolchain GCC.
    """
    return _commit_of(prefix, PICOLIBC_TAG), _commit_of(prefix, GCC_TAG)


def root_libgcc_only(prefix: Path) -> bool:
    """Diz se a imagem só tem a `libgcc` padrão.

    Parameters
    ----------
    prefix : Path
        A pasta da toolchain.

    Returns
    -------
    bool
        True quando a `libgcc` e os `crt` das outras variantes vêm do
        `libs-build`.
    """
    return (prefix / LIBGCC_ROOT_ONLY).is_file()


def generator_available(builder: str, gcc: str) -> bool:
    """Diz se esta máquina pode gerar as bibliotecas de uma variante.

    Parameters
    ----------
    builder : str
        O gerador, por nome ou caminho.
    gcc : str
        O driver, cuja pasta tem os fontes da imagem.

    Returns
    -------
    bool
        True quando existem o gerador e os fontes de que ele constrói,
        pois uma imagem pode levar o `libs-build` e ainda não o
        `libs-src`.
    """
    if shutil.which(builder) is None:
        return False
    needed = ["gcc", "picolibc"]
    found = shutil.which(gcc) is not None
    # Sem a libgcc das variantes, ela também é gerada.
    if found and root_libgcc_only(toolchain_prefix(gcc)):
        needed.append("gcc-support")
    source = os.environ.get("LIBS_SRC")
    if not source:
        prefix = os.environ.get("LIBS_PREFIX")
        if not prefix:
            if not found:
                return False
            prefix = str(toolchain_prefix(gcc))
        source = str(Path(prefix) / "libs-src")
    return all((Path(source) / name).is_dir() for name in needed)
