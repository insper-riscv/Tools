"""A camada de semihosting de um programa Rust.

C e C++ usam a da picolibc (`--oslib=semihost`); Rust não tem uma
padrão, então o Tools traz um módulo pequeno para copiar no crate.
"""

from importlib.resources import files
from pathlib import Path

RUST_MODULE = "semihosting.rs"


def write_rust_module(folder: Path) -> Path:
    """Grava o módulo de semihosting de Rust numa pasta.

    Parameters
    ----------
    folder : Path
        A pasta de fontes do crate, criada quando falta.

    Returns
    -------
    Path
        O arquivo gravado.
    """
    folder.mkdir(parents=True, exist_ok=True)
    source = files("riscv_tools.debug_session").joinpath(RUST_MODULE)
    path = folder / RUST_MODULE
    path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return path
