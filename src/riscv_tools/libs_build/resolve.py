"""Resolve the libraries a `-march` and `-mabi` link with."""

from dataclasses import dataclass
from pathlib import Path

from riscv_tools.libs_build.cache import Cache
from riscv_tools.libs_build.choice import Prober, is_prebuilt
from riscv_tools.libs_build.debug import library_sources, write_gdbinit
from riscv_tools.libs_build.generate import Builder, ensure
from riscv_tools.libs_build.image import image_commits
from riscv_tools.libs_build.key import (
    CacheKey,
    library_march,
    width_of,
)
from riscv_tools.libs_build.stamp import verify

# A pasta do cache de um projeto, sob a raiz dele.
DEFAULT_CACHE = Path("build") / "libs"


@dataclass(frozen=True)
class Libraries:
    """Where the libraries of a request are.

    Parameters
    ----------
    key : CacheKey
        The key of the request.
    folder : Path or None
        The cache folder with the generated libraries; None when the
        image has the variant or, in a dry run, none is generated yet.
    prebuilt : bool
        True when the image already has the variant, so there is nothing
        to put on the link line.
    """

    key: CacheKey
    folder: Path | None
    prebuilt: bool = False


def key_of(march: str, abi: str, prefix: Path) -> CacheKey:
    """Build the key of a request on the toolchain of an image.

    Parameters
    ----------
    march : str
        The `-march` value of the request.
    abi : str
        The `-mabi` value.
    prefix : Path
        The toolchain folder with the tag files of the image.

    Returns
    -------
    CacheKey
        The key; its `-march` has no `Zicsr` and the like.
    """
    picolibc, gcc = image_commits(prefix)
    short = library_march(march)
    return CacheKey(short, abi, width_of(short), picolibc, gcc)


def resolve(
    toolchain: Prober,
    prefix: Path,
    request: tuple[str, str],
    cache: Cache,
    builder: Builder,
) -> Libraries:
    """Find the libraries of a request, generating them when needed.

    Parameters
    ----------
    toolchain : Prober
        The toolchain of the image.
    prefix : Path
        The toolchain folder with the tag files of the image.
    request : tuple of (str, str)
        The `-march` and `-mabi` values.
    cache : Cache
        The cache of generated libraries, which also gets the `gdbinit`
        that finds their sources.
    builder : Builder
        What generates a variant the image does not have.

    Returns
    -------
    Libraries
        The key and the folder, or no folder when the image has it.
    """
    key = key_of(request[0], request[1], prefix)
    if is_prebuilt(toolchain, key.march, key.mabi):
        return Libraries(key, None, prebuilt=True)
    folder = ensure(
        cache,
        key.folder_name(),
        lambda found: verify(found, key),
        lambda out: builder(key, out),
    )
    write_gdbinit(cache.root, library_sources(prefix, folder))
    return Libraries(key, folder)


def find(cache: Cache, key: CacheKey) -> Path | None:
    """Find the libraries of a key in the cache.

    Parameters
    ----------
    cache : Cache
        The cache.
    key : CacheKey
        The key.

    Returns
    -------
    Path or None
        The folder, checked, or None.
    """
    return cache.lookup(key.folder_name(), lambda found: verify(found, key))


def link_flags(libraries: Libraries) -> list[str]:
    """Write the options that make a link use the generated libraries.

    The `-B` finds the generated `crt0` and the `-L` goes before the
    folders of the image, because the linker takes the first `libc.a` it
    finds. The `picolibc.specs` of the image stays, since the build
    without multilib does not make one.

    Parameters
    ----------
    libraries : Libraries
        The result of `resolve`.

    Returns
    -------
    list of str
        `-B<folder>/` and `-L<folder>`, or nothing when the image has
        the variant.
    """
    if libraries.folder is None:
        return []
    return [f"-B{libraries.folder}/", f"-L{libraries.folder}"]


def header_flags(libraries: Libraries) -> list[str]:
    """Write the options that make a C++ compile use the headers.

    Parameters
    ----------
    libraries : Libraries
        The result of `resolve`.

    Returns
    -------
    list of str
        `-isystem<folder>/include`, or nothing when the image has the
        variant.
    """
    if libraries.folder is None:
        return []
    return [f"-isystem{libraries.folder / 'include'}"]
