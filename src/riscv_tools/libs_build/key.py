"""The key that names a generated library."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass

# Extensões que não mudam o código de uma biblioteca C ou C++: só
# liberam instruções de sistema ou dicas, que o compilador não emite.
NEUTRAL_EXTENSIONS = frozenset(
    {"zicsr", "zifencei", "zicntr", "zihpm", "zihintpause"}
)
_VERSION_RE = re.compile(r"\d+p\d+$")
_WIDTH_RE = re.compile(r"^rv(32|64)")


class LibsBuildError(RuntimeError):
    """The libraries of a request cannot be found or generated."""


@dataclass(frozen=True)
class CacheKey:
    """What decides the content of a generated library.

    Parameters
    ----------
    march : str
        The `-march` value the library is built for.
    mabi : str
        The `-mabi` value.
    width : int
        32 or 64.
    picolibc_commit : str
        The commit of the picolibc the image carries.
    gcc_commit : str
        The commit of the GCC toolchain the image carries.
    """

    march: str
    mabi: str
    width: int
    picolibc_commit: str
    gcc_commit: str

    def digest(self) -> str:
        """Hash the five fields.

        Returns
        -------
        str
            The first 16 hexadecimal digits of the SHA-256.
        """
        text = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def folder_name(self) -> str:
        """Name the folder of the key in the cache.

        Returns
        -------
        str
            The `-march`, the `-mabi`, the width and the digest.
        """
        return f"{self.march}-{self.mabi}-{self.width}-{self.digest()}"


def width_of(march: str) -> int:
    """Read the width a `-march` value asks for.

    Parameters
    ----------
    march : str
        A value that starts with `rv32` or `rv64`.

    Returns
    -------
    int
        32 or 64.

    Raises
    ------
    LibsBuildError
        The value starts with neither.
    """
    found = _WIDTH_RE.match(march.lower())
    if not found:
        raise LibsBuildError(f"not a 32 or 64 bit -march value: {march!r}")
    return int(found[1])


def library_march(march: str) -> str:
    """Drop from a `-march` value the extensions the libraries ignore.

    Parameters
    ----------
    march : str
        The `-march` value of a request.

    Returns
    -------
    str
        The same value without `Zicsr` and the other extensions of
        `NEUTRAL_EXTENSIONS`, so that two requests that differ only by
        them share one library.
    """
    first, *rest = march.split("_")
    kept = [
        token
        for token in rest
        if _VERSION_RE.sub("", token.lower()) not in NEUTRAL_EXTENSIONS
    ]
    return "_".join([first, *kept])
