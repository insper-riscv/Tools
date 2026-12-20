"""Fixtures compartilhadas por toda a suíte de testes."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from support import link_bare

from riscv_tools.memory_map import set_override


@pytest.fixture
def build_bare_elf(
    tmp_path: Path,
) -> Callable[[str, str], Path]:
    """Retorna uma função que liga assembly e um script em um ELF."""

    def build(asm: str, script: str) -> Path:
        """Grava o asm e o script em tmp_path e depois os liga."""
        src = tmp_path / "bare.S"
        src.write_text(asm)
        ld = tmp_path / "bare.ld"
        ld.write_text(script)
        elf = tmp_path / "bare.elf"
        link_bare([src], ld, elf)
        return elf

    return build


@pytest.fixture(autouse=True)
def reset_profile_override() -> Iterator[None]:
    """Executa cada teste com o perfil que a sua plataforma nomeia."""
    set_override(None)
    yield
    set_override(None)
