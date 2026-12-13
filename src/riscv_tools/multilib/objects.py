"""Read what `readelf -h -A` says about objects and archives."""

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
    """What one object records about how it was built.

    Parameters
    ----------
    name : str
        The member name in an archive, or the file name.
    xlen : int
        32 or 64, the class of the ELF file.
    abi : str
        The ABI of the header flags, such as `ilp32` or `lp64d`.
    arch : Arch or None
        The `Tag_RISCV_arch` attribute; None when the object has none.
    """

    name: str
    xlen: int
    abi: str
    arch: Arch | None


def abi_of_header(xlen: int, flags: int) -> str:
    """Name the ABI that the flags of an ELF header record.

    Parameters
    ----------
    xlen : int
        32 or 64.
    flags : int
        The `e_flags` field.

    Returns
    -------
    str
        `ilp32`, `ilp32f`, `ilp32d`, `ilp32e` or the `lp64` ones.
    """
    base = "ilp32" if xlen == _XLEN32 else "lp64"
    suffix = _FLOAT_ABIS[(flags >> _FLOAT_SHIFT) & _FLOAT_MASK]
    return base + suffix + ("e" if flags & _RVE_BIT else "")


def _object_of(name: str, lines: list[str]) -> ObjectInfo | None:
    """Read the block of one ELF file.

    Parameters
    ----------
    name : str
        The name of the object.
    lines : list of str
        The lines from its ELF header to the next one.

    Returns
    -------
    ObjectInfo or None
        None when the block has no class or no flags.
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
    """Read the output of `readelf -h -A` of one file.

    Parameters
    ----------
    text : str
        The output; an archive has one `File:` line per member.
    name : str
        The name to give to a file that is not an archive.

    Returns
    -------
    list of ObjectInfo
        One entry per ELF file found.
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
