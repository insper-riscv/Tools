"""Lê as strings de arquitetura do GCC e dos objetos."""

import re
from dataclasses import dataclass

_ARCH_RE = re.compile(r"^rv(32|64|128)(.+)$")
_VERSION_RE = re.compile(r"\d+p\d+$")
_LETTER_VERSION_RE = re.compile(r"\d+(p\d+)?")
# Iniciais dos nomes de várias letras (`zicsr`, `smaia`, `xvendor`).
_LONG_PREFIXES = ("z", "s", "x")


@dataclass(frozen=True)
class Arch:
    """Uma arquitetura, com a largura e os nomes das extensões.

    Parameters
    ----------
    text : str
        A string como foi escrita, como `rv32i2p1_m2p0`.
    xlen : int
        32 ou 64.
    names : frozenset of str
        A letra da base e cada extensão, sem versões.
    """

    text: str
    xlen: int
    names: frozenset[str]


def _names_of(token: str) -> list[str]:
    """Divide um token de string de arquitetura em nomes de extensão.

    Parameters
    ----------
    token : str
        Um trecho entre sublinhados, como `zicsr2p0` ou `imafdc`.

    Returns
    -------
    list of str
        Os nomes sem versões.
    """
    if token.startswith(_LONG_PREFIXES):
        return [_VERSION_RE.sub("", token)]
    return list(_LETTER_VERSION_RE.sub("", token))


def parse_arch(text: str) -> Arch:
    """Lê uma string de arquitetura.

    Parameters
    ----------
    text : str
        Um valor de `-march` ou um atributo `Tag_RISCV_arch`, com ou sem
        versões.

    Returns
    -------
    Arch
        A largura e os nomes das extensões.

    Raises
    ------
    ValueError
        A string não começa com `rv32`, `rv64` nem `rv128`.
    """
    found = _ARCH_RE.match(text.strip().lower())
    if not found:
        raise ValueError(f"not a RISC-V architecture string: {text!r}")
    tokens = [token for token in found[2].split("_") if token]
    names = {name for token in tokens for name in _names_of(token)}
    return Arch(text=text, xlen=int(found[1]), names=frozenset(names))


def ordered(names: frozenset[str]) -> list[str]:
    """Ordena nomes de extensão, as de uma letra primeiro.

    Parameters
    ----------
    names : frozenset of str
        Os nomes.

    Returns
    -------
    list of str
        Os nomes de uma letra antes dos demais, cada grupo em ordem
        alfabética.
    """
    return sorted(names, key=lambda name: (len(name) > 1, name))
