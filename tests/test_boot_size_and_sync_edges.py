"""boot_size e extensions sync: ASSERT, .text e o bloco certo."""

from pathlib import Path

import pytest

from riscv_tools.boot_size import core as boot_size
from riscv_tools.extensions import sync


def test_an_assert_with_nested_parentheses_is_dropped() -> None:
    """Dois níveis de parênteses e um `)` na mensagem."""
    text = (
        "ASSERT(. <= (ORIGIN(m) + ALIGN(LENGTH(m), (4))),\n"
        '  "exceeds :)")\n'
        'ASSERT(SIZEOF(.a) <= 4, "a grew")\n'
    )
    out = boot_size.measure_script(text)
    assert "exceeds" not in out
    assert "a grew" in out
    assert out.startswith("ASSERT(SIZEOF") is True


def test_an_image_without_text_is_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Sem seção `.text*`, não se pode ler um tamanho negativo."""

    def run(_command: list[str]) -> str:
        return "Idx Name Size VMA\n  0 .rodata 00000004 00000000 0 0\n"

    monkeypatch.setattr(boot_size, "_run", run)
    with pytest.raises(ValueError, match=r"\.text"):
        boot_size.image_end("objdump", tmp_path / "x.elf")


def test_requires_is_searched_only_in_the_component() -> None:
    """Componente sem `requires:` não edita o componente seguinte."""
    text = "  A:\n    sources:\n      - a\n  B:\n    requires: [x]\n"
    with pytest.raises(ValueError, match="requires"):
        sync.update_requires(text, r"^  A:$", lambda _current: ["y"])
    assert "requires: [y]" in sync.update_requires(
        text, r"^  B:$", lambda _current: ["y"]
    )
