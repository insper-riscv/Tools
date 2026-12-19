"""boot_size e extensions sync: ASSERT, .text e o bloco certo."""

from pathlib import Path

import pytest
from support import check_equal, check_in, check_not_in

from riscv_tools.boot_size import core as boot_size
from riscv_tools.extensions import sync


def test_an_assert_with_nested_parentheses_is_dropped() -> None:
    """Two levels of parentheses and a `)` in the message."""
    text = (
        "ASSERT(. <= (ORIGIN(m) + ALIGN(LENGTH(m), (4))),\n"
        '  "exceeds :)")\n'
        'ASSERT(SIZEOF(.a) <= 4, "a grew")\n'
    )
    out = boot_size.measure_script(text)
    check_not_in("exceeds", out)
    check_in("a grew", out)
    check_equal(out.startswith("ASSERT(SIZEOF"), True)


def test_an_image_without_text_is_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No `.text*` section must not read as a negative size."""

    def run(_command: list[str]) -> str:
        return "Idx Name Size VMA\n  0 .rodata 00000004 00000000 0 0\n"

    monkeypatch.setattr(boot_size, "_run", run)
    with pytest.raises(ValueError, match=r"\.text"):
        boot_size.image_end("objdump", tmp_path / "x.elf")


def test_requires_is_searched_only_in_the_component() -> None:
    """A component without `requires:` does not edit the next one."""
    text = "  A:\n    sources:\n      - a\n  B:\n    requires: [x]\n"
    with pytest.raises(ValueError, match="requires"):
        sync.update_requires(text, r"^  A:$", lambda _current: ["y"])
    check_in(
        "requires: [y]",
        sync.update_requires(text, r"^  B:$", lambda _current: ["y"]),
    )
