"""Tests for the FreeRTOS files generated from the memory map."""

from pathlib import Path
from typing import Any

import pytest
from freertos_support import SECTION, freertos_platform
from support import (
    MAP_REGIONS,
    MAP_RESERVED,
    check_equal,
    check_in,
    check_not_in,
    dump_platform,
)

from riscv_tools.memory_map import check_all, render_all, write_all

# The RAM of the map ends at `stdout` (0x2FBE0) and starts at 0x8000.
RAM_SIZE = 0x2FBE0 - 0x8000


def _render(tmp_path: Path, **section: Any) -> dict[Path, str]:
    platform = freertos_platform(**section)
    path = tmp_path / "platform.yaml"
    path.write_text(dump_platform(platform))
    return render_all(path, tmp_path)


def _ld(tmp_path: Path, **section: Any) -> str:
    return _render(tmp_path, **section)[tmp_path / "out/freertos.ld"]


def test_the_section_writes_the_three_files(tmp_path: Path) -> None:
    """The linker script, the start-up code and the atomic calls."""
    files = _render(tmp_path)
    check_equal(
        sorted(path.name for path in files if path.parent.name == "out"),
        ["atomics.c", "crt0.S", "freertos.ld"],
    )


def test_only_the_files_named_are_written(tmp_path: Path) -> None:
    """A section with one path writes that file."""
    path = tmp_path / "platform.yaml"
    platform = {
        "regions": MAP_REGIONS,
        "reserved": MAP_RESERVED,
        "boot": {"entry": "0x800", "wait_restart": "0x100"},
        "generate": {"freertos": {"atomics": "out/atomics.c"}},
    }
    path.write_text(dump_platform(platform))
    check_equal(list(render_all(path, tmp_path)), [tmp_path / "out/atomics.c"])


def test_the_memories_come_from_the_platform(tmp_path: Path) -> None:
    """The ROM and the RAM of the script are the ones of the map."""
    text = _ld(tmp_path)
    check_in("instr (rx!w) : ORIGIN = 0x800, LENGTH = 0x7800", text)
    check_in(f"data (w!rx) : ORIGIN = 0x8000, LENGTH = 0x{RAM_SIZE:X}", text)


def test_the_ram_follows_the_limit(tmp_path: Path) -> None:
    """Without `data_limit` the RAM goes to the end of the region."""
    text = _ld(tmp_path, data_limit=None)
    check_in("data (w!rx) : ORIGIN = 0x8000, LENGTH = 0x28000", text)


def test_the_stack_is_a_sixteenth_of_the_ram_by_default(
    tmp_path: Path,
) -> None:
    """The default size comes from the RAM, aligned to 16 bytes."""
    want = -(-(RAM_SIZE // 16) // 16) * 16
    check_in(f"__stack_size = 0x{want:X};", _ld(tmp_path))


def test_the_stack_size_can_be_asked(tmp_path: Path) -> None:
    """`stack_size` takes a number or an expression."""
    check_in("__stack_size = 0x2000;", _ld(tmp_path, stack_size="8K"))


def test_the_heap_is_what_lies_below_the_stack(tmp_path: Path) -> None:
    """Without `heap_size` the heap ends where the stack starts."""
    check_in("__heap_end = __stack_bottom;", _ld(tmp_path))


def test_the_heap_size_can_be_asked(tmp_path: Path) -> None:
    """`heap_size` bounds the heap from its start."""
    check_in(
        "__heap_end = __heap_start + 0x4000;",
        _ld(tmp_path, heap_size="16K"),
    )


def test_the_script_defines_the_symbols_of_the_runtime(
    tmp_path: Path,
) -> None:
    """The stack, the heap and the thread-local block have a name."""
    text = _ld(tmp_path)
    for name in (
        "__stack_top",
        "__stack_bottom",
        "__stack_size",
        "__heap_start",
        "__heap_end",
        "__heap_size",
        "__data_start",
        "__data_source",
        "__data_end",
        "__bss_start",
        "__bss_end",
        "__global_pointer$",
        "__tls_base",
        "__tdata_size",
        "__tbss_size",
    ):
        check_in(name, text)


def test_the_crt0_sets_what_the_boot_memory_does_not(tmp_path: Path) -> None:
    """gp, sp, .data, .bss and the thread pointer, then main."""
    text = _render(tmp_path)[tmp_path / "out/crt0.S"]
    for line in (
        "la      gp, __global_pointer$",
        "la      sp, __stack_top",
        "la      t1, __data_source",
        "la      t0, __bss_start",
        "call    _set_tls",
        "call    main",
        "sw      s0, 0(t0)",
    ):
        check_in(line, text)
    check_not_in("mtvec", text.replace("installs no mtvec", ""))


def test_tls_false_leaves_the_thread_pointer_alone(tmp_path: Path) -> None:
    """Without TLS the crt0 does not call `_set_tls`."""
    text = _render(tmp_path, tls=False)[tmp_path / "out/crt0.S"]
    check_not_in("_set_tls", text)


def test_the_atomic_calls_switch_the_interrupts_off(tmp_path: Path) -> None:
    """Each call runs between a clear and a restore of mstatus.MIE."""
    text = _render(tmp_path)[tmp_path / "out/atomics.c"]
    check_in("csrrci %0, mstatus, 8", text)
    check_in("csrsi mstatus, 8", text)
    check_in("ATOMIC_SIZED(4, unsigned int)", text)
    check_in("RV32_ATOMICS_SPINLOCK", text)


def test_an_unknown_key_is_refused(tmp_path: Path) -> None:
    """A mistyped key does not pass in silence."""
    with pytest.raises(ValueError, match="unknown keys"):
        _render(tmp_path, stack="8K")


def test_the_script_needs_rom_and_ram(tmp_path: Path) -> None:
    """A linker script without regions is refused."""
    with pytest.raises(ValueError, match="needs instr and data"):
        _render(tmp_path, instr=None, data=None)


@pytest.mark.parametrize("key", ["stack_size", "heap_size"])
def test_a_size_must_be_positive(tmp_path: Path, key: str) -> None:
    """Zero is not a size."""
    with pytest.raises(ValueError, match="must be positive"):
        _render(tmp_path, **{key: "0"})


def test_the_stack_cannot_be_the_whole_ram(tmp_path: Path) -> None:
    """A stack as large as the RAM leaves nothing for the data."""
    with pytest.raises(ValueError, match="whole data memory"):
        _render(tmp_path, stack_size="512K")


def test_tls_must_be_a_boolean(tmp_path: Path) -> None:
    """A string is not a switch."""
    with pytest.raises(ValueError, match="true or false"):
        _render(tmp_path, tls="yes")


def test_a_platform_without_the_section_writes_nothing(
    tmp_path: Path,
) -> None:
    """The key is opt-in."""
    platform = {
        "regions": MAP_REGIONS,
        "reserved": MAP_RESERVED,
        "boot": {"entry": "0x800", "wait_restart": "0x100"},
        "generate": {"specs": {**SECTION, "path": "out/x.specs"}},
    }
    path = tmp_path / "platform.yaml"
    path.write_text(dump_platform(platform))
    names = {p.name for p in render_all(path, tmp_path)}
    check_equal(names, {"x.specs"})


def test_check_compares_the_written_files(tmp_path: Path) -> None:
    """A changed script fails `check`, a regenerated one passes."""
    _render(tmp_path)
    write_all(tmp_path / "platform.yaml", tmp_path)
    check_equal(check_all(tmp_path / "platform.yaml", tmp_path)[1], [])
    script = tmp_path / "out" / "freertos.ld"
    script.write_text(script.read_text() + "/* hand edit */\n")
    check_equal(len(check_all(tmp_path / "platform.yaml", tmp_path)[1]), 1)
