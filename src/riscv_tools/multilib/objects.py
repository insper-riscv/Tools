"""Lê o que o `readelf -h -A` diz sobre objetos e arquivos `.a`."""

import re
from dataclasses import dataclass

from riscv_tools.multilib.arch import Arch, parse_arch

_MEMBER_RE = re.compile(r"^File: .*\((.+)\)\s*$")
_CLASS_RE = re.compile(r"^\s*Class:\s*ELF(32|64)\s*$")
_FLAGS_RE = re.compile(r"^\s*Flags:\s*(0x[0-9a-fA-F]+)")
_ARCH_TAG_RE = re.compile(r'^\s*Tag_RISCV_arch:\s*"([^"]+)"')
# Campos de `e_flags` da psABI do RISC-V.
_FLOAT_SHIFT = 1
_FLOAT_MASK = 3
_RVE_BIT = 8
_FLOAT_ABIS = ("", "f", "d", "q")
_XLEN32 = 32


@dataclass(frozen=True)
class ObjectInfo:
    """O que um objeto registra sobre como foi construído.

    Parameters
    ----------
    name : str
        O nome do membro num arquivo `.a`, ou o nome do arquivo.
    xlen : int
        32 ou 64, a classe do arquivo ELF.
    abi : str
        A ABI das flags do cabeçalho, como `ilp32` ou `lp64d`.
    arch : Arch or None
        O atributo `Tag_RISCV_arch`. É None quando o objeto não o tem.
    """

    name: str
    xlen: int
    abi: str
    arch: Arch | None


def abi_of_header(xlen: int, flags: int) -> str:
    """Nomeia a ABI que as flags de um cabeçalho ELF registram.

    Parameters
    ----------
    xlen : int
        32 ou 64.
    flags : int
        O campo `e_flags`.

    Returns
    -------
    str
        `ilp32`, `ilp32f`, `ilp32d`, `ilp32e` ou as `lp64`.
    """
    base = "ilp32" if xlen == _XLEN32 else "lp64"
    suffix = _FLOAT_ABIS[(flags >> _FLOAT_SHIFT) & _FLOAT_MASK]
    return base + suffix + ("e" if flags & _RVE_BIT else "")


def _object_of(name: str, lines: list[str]) -> ObjectInfo | None:
    """Lê o bloco de um arquivo ELF.

    Parameters
    ----------
    name : str
        O nome do objeto.
    lines : list of str
        As linhas do cabeçalho ELF dele até o próximo.

    Returns
    -------
    ObjectInfo or None
        None quando o bloco não tem classe ou não tem flags.
    """
    xlen = 0
    flags: int | None = None
    arch: Arch | None = None
    for line in lines:
        if found := _CLASS_RE.match(line):
            xlen = int(found[1])
        elif found := _FLAGS_RE.match(line):
            flags = int(found[1], 16)
        elif found := _ARCH_TAG_RE.match(line):
            arch = parse_arch(found[1])
    if not xlen or flags is None:
        return None
    return ObjectInfo(name, xlen, abi_of_header(xlen, flags), arch)


def parse_readelf(text: str, name: str) -> list[ObjectInfo]:
    """Lê a saída do `readelf -h -A` de um arquivo.

    Parameters
    ----------
    text : str
        A saída. Um arquivo `.a` tem uma linha `File:` por membro.
    name : str
        O nome a dar a um arquivo que não é um `.a`.

    Returns
    -------
    list of ObjectInfo
        Uma entrada por arquivo ELF achado.
    """
    blocks: list[tuple[str, list[str]]] = []
    member = name
    for line in text.splitlines():
        if found := _MEMBER_RE.match(line):
            member = found[1]
        elif line.startswith("ELF Header:"):
            blocks.append((member, []))
        elif blocks:
            blocks[-1][1].append(line)
    read = [_object_of(label, lines) for label, lines in blocks]
    return [info for info in read if info is not None]
