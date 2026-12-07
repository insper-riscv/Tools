"""One adapter for each language: what to run and how to read it."""

from collections.abc import Callable

from riscv_tools.guides.adapters import (
    bash,
    c_cpp,
    dart,
    dockerfile,
    markdown,
    python,
    rust,
    vhdl,
)
from riscv_tools.guides.model import Context, ToolSpec

ADAPTERS: dict[str, Callable[[Context], list[ToolSpec]]] = {
    "python": python.specs,
    "vhdl": vhdl.specs,
    "c-cpp": c_cpp.specs,
    "rust": rust.specs,
    "bash": bash.specs,
    "dockerfile": dockerfile.specs,
    "markdown": markdown.specs,
    "dart": dart.specs,
}

__all__ = ["ADAPTERS"]
