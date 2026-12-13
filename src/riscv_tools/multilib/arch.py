"""Read the architecture strings of the GCC and of the objects."""

import re
from dataclasses import dataclass

_ARCH_RE = re.compile(r"^rv(32|64|128)(.+)$")
_VERSION_RE = re.compile(r"\d+p\d+$")
_LETTER_VERSION_RE = re.compile(r"\d+(p\d+)?")
# Iniciais dos nomes de várias letras (`zicsr`, `smaia`, `xvendor`).
_LONG_PREFIXES = ("z", "s", "x")


@dataclass(frozen=True)
class Arch:
    """An architecture: the width and the names of the extensions.

    Parameters
    ----------
    text : str
        The string as written, such as `rv32i2p1_m2p0`.
    xlen : int
        32 or 64.
    names : frozenset of str
        The base letter and each extension, without versions.
    """

    text: str
    xlen: int
    names: frozenset[str]


def _names_of(token: str) -> list[str]:
    """Split one token of an architecture string into extension names.

    Parameters
    ----------
    token : str
        A part between underscores, such as `zicsr2p0` or `imafdc`.

    Returns
    -------
    list of str
        The names without versions.
    """
    if token.startswith(_LONG_PREFIXES):
        return [_VERSION_RE.sub("", token)]
    return list(_LETTER_VERSION_RE.sub("", token))


def parse_arch(text: str) -> Arch:
    """Read an architecture string.

    Parameters
    ----------
    text : str
        A `-march` value or a `Tag_RISCV_arch` attribute, with or
        without versions.

    Returns
    -------
    Arch
        The width and the extension names.

    Raises
    ------
    ValueError
        The string does not start with `rv32`, `rv64` or `rv128`.
    """
    found = _ARCH_RE.match(text.strip().lower())
    if not found:
        raise ValueError(f"not a RISC-V architecture string: {text!r}")
    tokens = [token for token in found[2].split("_") if token]
    names = {name for token in tokens for name in _names_of(token)}
    return Arch(text=text, xlen=int(found[1]), names=frozenset(names))


def ordered(names: frozenset[str]) -> list[str]:
    """Sort extension names, single letters first.

    Parameters
    ----------
    names : frozenset of str
        The names.

    Returns
    -------
    list of str
        The names by length and then alphabetically.
    """
    return sorted(names, key=lambda name: (len(name) > 1, name))
