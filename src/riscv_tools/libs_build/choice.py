"""Decide whether the image already carries the library of a request."""

from pathlib import Path
from typing import Protocol

from riscv_tools.libs_build.key import NEUTRAL_EXTENSIONS
from riscv_tools.multilib.arch import Arch
from riscv_tools.multilib.objects import ObjectInfo

# As bibliotecas que o link de um programa C++ precisa da variante. A
# libgcc entra porque há imagem que só traz a da variante padrão.
_NEEDED = ("libgcc.a", "libc.a", "libstdc++.a")
ROOT = "."


class Prober(Protocol):
    """What the decision asks of a `multilib.Toolchain`."""

    def probe(
        self, march: str | None = None, abi: str | None = None
    ) -> ObjectInfo:
        """Compile an empty object and read what the GCC records."""
        ...

    def variants(self, march: str, abi: str) -> list[tuple[Arch, str]]:
        """List the variants the toolchain was built with."""
        ...

    def multidir(self, march: str, abi: str) -> str:
        """Read the library folder that the GCC picks for a variant."""
        ...

    def library(self, march: str, abi: str, name: str) -> Path | None:
        """Find the file the driver links for a library name."""
        ...


def _is_listed(toolchain: Prober, march: str, abi: str) -> bool:
    """Tell whether a variant of the GCC has exactly this request.

    Parameters
    ----------
    toolchain : Prober
        The toolchain of the image.
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.

    Returns
    -------
    bool
        True when a variant, or the default one, has the same width,
        the same ABI and the same extensions the compiler expands the
        request to.

    Raises
    ------
    ValueError
        The compiler records no architecture in its objects.
    """
    wanted = toolchain.probe(march, abi)
    default = toolchain.probe()
    if wanted.arch is None or default.arch is None:
        raise ValueError("the compiler records no architecture in objects")
    built = [
        (arch.xlen, arch.names - NEUTRAL_EXTENSIONS, built_abi)
        for arch, built_abi in toolchain.variants(march, abi)
    ]
    default_names = default.arch.names - NEUTRAL_EXTENSIONS
    built.append((default.xlen, default_names, default.abi))
    names = wanted.arch.names - NEUTRAL_EXTENSIONS
    return (wanted.xlen, names, abi) in built


def _has_files(toolchain: Prober, march: str, abi: str) -> bool:
    """Tell whether the libraries of the variant are on disk.

    The GCC lists every variant it was built with, but the image may
    carry the libraries of only some. For a variant without them the
    driver falls back to the library of another folder, so the file
    has to sit in the folder of the variant.

    Parameters
    ----------
    toolchain : Prober
        The toolchain of the image.
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.

    Returns
    -------
    bool
        True when `libgcc.a`, `libc.a` and `libstdc++.a` of the variant
        exist.
    """
    folder = toolchain.multidir(march, abi)
    for name in _NEEDED:
        found = toolchain.library(march, abi, name)
        if found is None:
            return False
        if folder not in ("", ROOT) and not found.parent.as_posix().endswith(
            folder
        ):
            return False
    return True


def is_prebuilt(toolchain: Prober, march: str, abi: str) -> bool:
    """Tell whether the image has the library of exactly this request.

    The GCC picks, among the variants it was built with, the closest to
    the request, and an exact one always wins. So the library exists
    when some variant (or the default one) has the same width, the same
    ABI and the same extensions the compiler expands the request to,
    and its files are in the image.

    Parameters
    ----------
    toolchain : Prober
        The toolchain of the image.
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.

    Returns
    -------
    bool
        True when no library has to be generated.
    """
    return _is_listed(toolchain, march, abi) and _has_files(
        toolchain, march, abi
    )
