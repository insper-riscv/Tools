"""O alvo e as features do Rust de um `-march` e um `-mabi`."""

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
    """Um alvo do `rustc` e as features que um núcleo tem além dele.

    Parameters
    ----------
    name : str
        O triple, ou o nome sem extensão da especificação de um alvo
        próprio.
    features : str
        O valor de `-C target-feature`, como `+m,+zba`. Pode ser vazio.
    spec : str
        O JSON da especificação de um alvo próprio. Vazio quando o
        `rustc` já tem o alvo embutido.
    """

    name: str
    features: str
    spec: str = ""


def _names(march: str, known: frozenset[str]) -> set[str]:
    """Lista as extensões de um `-march` que o `rustc` conhece.

    Parameters
    ----------
    march : str
        O valor de `-march`.
    known : frozenset of str
        As features do `rustc`.

    Returns
    -------
    set of str
        As extensões, sem a letra da base.
    """
    found = set((parse_arch(march).names - _BASE_LETTERS) & known)
    # O `M` já traz o `Zmmul`, que o rustc ainda não dá por estável.
    if "m" in found:
        found.discard("zmmul")
    return found


def _feature_text(plus: set[str], minus: set[str]) -> str:
    """Escreve um valor de `target-feature`.

    Parameters
    ----------
    plus : set of str
        Features a ligar.
    minus : set of str
        Features a desligar.

    Returns
    -------
    str
        O valor separado por vírgulas.
    """
    return ",".join(
        [f"+{name}" for name in sorted(plus)]
        + [f"-{name}" for name in sorted(minus)]
    )


def _rv32(names: set[str], embedded: bool) -> RustTarget:
    """Escolhe o alvo embutido de um núcleo de 32 bits.

    Parameters
    ----------
    names : set of str
        As extensões do núcleo.
    embedded : bool
        True para a base E.

    Returns
    -------
    RustTarget
        O alvo.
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
    """Escreve a especificação do alvo de um núcleo de 64 bits.

    O `rustc` não tem alvo bare-metal de 64 bits abaixo do `imac`, por
    isso o do núcleo é escrito por extenso, a partir do `imac`.

    Parameters
    ----------
    names : set of str
        As extensões do núcleo.
    embedded : bool
        True para a base E.
    abi : str
        O valor de `-mabi`.

    Returns
    -------
    RustTarget
        O alvo, com as features dentro da especificação.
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
    """Deriva o alvo do Rust de um núcleo.

    Parameters
    ----------
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.
    known : frozenset of str
        As features de alvo do `rustc`. As demais extensões ficam de
        fora, já que o compilador não pode usá-las.

    Returns
    -------
    RustTarget
        O alvo e as features dele.

    Raises
    ------
    LibsBuildError
        A ABI passa ponto flutuante em registradores, que o núcleo do
        Tools não tem.
    """
    embedded = "e" in parse_arch(march).names
    if abi not in ("ilp32", "ilp32e", "lp64", "lp64e"):
        raise LibsBuildError(f"no Rust target for -mabi={abi}")
    names = _names(march, known)
    if width_of(march) == _XLEN32:
        return _rv32(names, embedded)
    return _rv64(names, embedded, abi)
