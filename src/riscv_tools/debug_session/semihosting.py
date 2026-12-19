"""The semihosting layer of a Rust program.

C and C++ take the one of picolibc (`--oslib=semihost`); Rust has no
standard one, so the Tools carries a small module to copy into the
crate.
"""

from importlib.resources import files
from pathlib import Path

RUST_MODULE = "semihosting.rs"


def write_rust_module(folder: Path) -> Path:
    """Write the Rust semihosting module into a folder.

    Parameters
    ----------
    folder : Path
        The source folder of the crate, created when missing.

    Returns
    -------
    Path
        The file written.
    """
    folder.mkdir(parents=True, exist_ok=True)
    source = files("riscv_tools.debug_session").joinpath(RUST_MODULE)
    path = folder / RUST_MODULE
    path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return path
