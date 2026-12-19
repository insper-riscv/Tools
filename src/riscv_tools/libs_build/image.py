"""Read the commits of the image, which key the cache."""

import os
import shutil
from pathlib import Path

from riscv_tools.libs_build.key import LibsBuildError

GCC_TAG = ".tag"
PICOLIBC_TAG = ".picolibc.tag"
# Marca a imagem que só traz a libgcc e os crt da variante padrão.
LIBGCC_ROOT_ONLY = ".libgcc-root-only"


def toolchain_prefix(gcc: str) -> Path:
    """Find the folder a GCC driver is installed under.

    Parameters
    ----------
    gcc : str
        The driver, by name or path.

    Returns
    -------
    Path
        The folder above the `bin` of the driver.

    Raises
    ------
    LibsBuildError
        The driver is not found.
    """
    found = shutil.which(gcc)
    if found is None:
        raise LibsBuildError(f"{gcc} was not found")
    return Path(found).resolve().parent.parent


def _commit_of(prefix: Path, name: str) -> str:
    """Read the commit on the first line of a tag file.

    Parameters
    ----------
    prefix : Path
        The toolchain folder.
    name : str
        The file name under it.

    Returns
    -------
    str
        The commit.

    Raises
    ------
    LibsBuildError
        The file is missing or its first line is empty.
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
    """Read the commits the image was built from.

    Parameters
    ----------
    prefix : Path
        The toolchain folder, such as `riscv-foundation/riscv32-elf`.

    Returns
    -------
    tuple of (str, str)
        The commit of the picolibc and the one of the GCC toolchain.
    """
    return _commit_of(prefix, PICOLIBC_TAG), _commit_of(prefix, GCC_TAG)


def root_libgcc_only(prefix: Path) -> bool:
    """Tell whether the image has only the default `libgcc`.

    Parameters
    ----------
    prefix : Path
        The toolchain folder.

    Returns
    -------
    bool
        True when the `libgcc` and the `crt`s of the other variants come
        from `libs-build`.
    """
    return (prefix / LIBGCC_ROOT_ONLY).is_file()


def generator_available(builder: str, gcc: str) -> bool:
    """Tell whether this machine can generate a variant's libraries.

    Parameters
    ----------
    builder : str
        The generator, by name or path.
    gcc : str
        The driver, whose folder has the sources of the image.

    Returns
    -------
    bool
        True when the generator and the sources it builds from exist:
        an image may carry `libs-build` and not yet `libs-src`.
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
