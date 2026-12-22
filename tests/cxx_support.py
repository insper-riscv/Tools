"""O que os testes de C++ na plataforma têm em comum."""

import subprocess
from pathlib import Path
from typing import Any

from support import GCC, tc

from riscv_tools.compiler import CxxLibraryMissingError, require_libstdcxx

RUNTIME = (
    Path(__file__).resolve().parent / "fixtures" / "cxx_min" / "runtime.c"
)

# Memórias grandes o bastante para a `libstdc++`, que não cabe nas do
# mapa de teste.
MEMORY_MAP: dict[str, Any] = {
    "regions": [
        {"name": "BOOT_MEMORY", "base": "0x0", "size": "2K", "exec": True},
        {"name": "INSTR", "base": "0x800", "size": "1022K", "exec": True},
        {"name": "DATA", "base": "0x100000", "size": "1024K", "kind": "ram"},
    ],
    "reserved": {
        "stdout": {"base": "0x1FFBE0", "size": "1K+8"},
        "tohost": {"base": "0x1FFFE8", "size": "8"},
        "fromhost": {"base": "0x1FFFF0", "size": "8"},
    },
}


# A seção `generate.specs` que liga o C++.
SPECS: dict[str, Any] = {
    "path": "out/cxx.specs",
    "instr": "INSTR",
    "data": "DATA",
    "data_limit": "stdout",
    "cxx": True,
}


def has_libstdcxx(march: str) -> bool:
    """Diz se o GCC do PATH tem a `libstdc++` de uma variante.

    Parameters
    ----------
    march : str
        O `-march`.

    Returns
    -------
    bool
        Falso sem a biblioteca ou sem o GCC.
    """
    try:
        require_libstdcxx(tc({"gcc": GCC}), march, "ilp32")
    except (
        CxxLibraryMissingError,
        FileNotFoundError,
        subprocess.CalledProcessError,
    ):
        return False
    return True
