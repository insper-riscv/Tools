"""The Rust target and features a `-march` and `-mabi` stand for."""

import json
from dataclasses import dataclass
from typing import Any

from riscv_tools.libs_build.key import LibsBuildError, width_of
from riscv_tools.multilib.arch import parse_arch

# Os alvos de 32 bits do rustc e as extensões que cada um já liga.
_RV32_BASES = {
    "riscv32i-unknown-none-elf": frozenset[str](),
    "riscv32imac-unknown-none-elf": frozenset({"m", "a", "c"}),
    "riscv32e-unknown-none-elf": frozenset[str](),
}
_XLEN32 = 32
_BASE_LETTERS = frozenset({"i", "e"})
_DATA_LAYOUT_64 = "e-m:e-p:64:64-i64:64-i128:128-n32:64-S128"
_DATA_LAYOUT_64E = "e-m:e-p:64:64-i64:64-i128:128-n32:64-S64"


@dataclass(frozen=True)
class RustTarget:
    """A target of the `rustc` and the features a core has over it.

    Parameters
    ----------
    name : str
        The triple, or the file stem of a custom target specification.
    features : str
        The `-C target-feature` value, such as `+m,+zba`; may be empty.
    spec : str
        The JSON of a custom target specification; empty when the
        `rustc` has the target built in.
    """

    name: str
    features: str
    spec: str = ""


def _names(march: str, known: frozenset[str]) -> set[str]:
    """List the extensions of a `-march` that the `rustc` knows.

    Parameters
    ----------
    march : str
        The `-march` value.
    known : frozenset of str
        The features of the `rustc`.

    Returns
    -------
    set of str
        The extensions, without the base letter.
    """
    found = set((parse_arch(march).names - _BASE_LETTERS) & known)
    # O `M` já traz o `Zmmul`, que o rustc ainda não dá por estável.
    if "m" in found:
        found.discard("zmmul")
    return found


def _feature_text(plus: set[str], minus: set[str]) -> str:
    """Write a `target-feature` value.

    Parameters
    ----------
    plus : set of str
        Features to turn on.
    minus : set of str
        Features to turn off.

    Returns
    -------
    str
        The comma separated value.
    """
    return ",".join(
        [f"+{name}" for name in sorted(plus)]
        + [f"-{name}" for name in sorted(minus)]
    )


def _rv32(names: set[str], embedded: bool) -> RustTarget:
    """Pick the built-in target of a 32-bit core.

    Parameters
    ----------
    names : set of str
        The extensions of the core.
    embedded : bool
        True for the base E.

    Returns
    -------
    RustTarget
        The target.
    """
    if embedded:
        name = "riscv32e-unknown-none-elf"
    elif "a" in names:
        # Só o alvo imac liga o compare-and-swap de 32 bits.
        name = "riscv32imac-unknown-none-elf"
    else:
        name = "riscv32i-unknown-none-elf"
    base = _RV32_BASES[name]
    return RustTarget(name, _feature_text(names - base, set(base) - names))


def _rv64(names: set[str], embedded: bool, abi: str) -> RustTarget:
    """Write the target specification of a 64-bit core.

    The `rustc` has no bare-metal target below `imac` for 64 bits, so
    that of the core is written out, after the `imac` one.

    Parameters
    ----------
    names : set of str
        The extensions of the core.
    embedded : bool
        True for the base E.
    abi : str
        The `-mabi` value.

    Returns
    -------
    RustTarget
        The target, with the features inside the specification.
    """
    features = set(names)
    if embedded:
        features.add("e")
    if "a" not in names:
        features.add("forced-atomics")
    spec: dict[str, Any] = {
        "arch": "riscv64",
        "atomic-cas": "a" in names,
        "code-model": "medium",
        "cpu": "generic-rv64",
        "crt-objects-fallback": "false",
        "data-layout": _DATA_LAYOUT_64E if embedded else _DATA_LAYOUT_64,
        "eh-frame-header": False,
        "emit-debug-gdb-scripts": False,
        "features": _feature_text(features, set[str]()),
        "linker": "rust-lld",
        "linker-flavor": "gnu-lld",
        "llvm-abiname": abi,
        "llvm-target": "riscv64",
        "max-atomic-width": 64,
        "panic-strategy": "abort",
        "relocation-model": "static",
        "target-pointer-width": 64,
    }
    name = f"riscv64{'e' if embedded else 'i'}-unknown-none-elf"
    return RustTarget(name, "", json.dumps(spec, indent=2, sort_keys=True))


def target_for(march: str, abi: str, known: frozenset[str]) -> RustTarget:
    """Derive the Rust target of a core.

    Parameters
    ----------
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.
    known : frozenset of str
        The target features of the `rustc`; other extensions are left
        out, since the compiler cannot use them.

    Returns
    -------
    RustTarget
        The target and its features.

    Raises
    ------
    LibsBuildError
        The ABI passes floating point in registers, which the core of
        the Tools does not have.
    """
    embedded = "e" in parse_arch(march).names
    if abi not in ("ilp32", "ilp32e", "lp64", "lp64e"):
        raise LibsBuildError(f"no Rust target for -mabi={abi}")
    names = _names(march, known)
    if width_of(march) == _XLEN32:
        return _rv32(names, embedded)
    return _rv64(names, embedded, abi)
