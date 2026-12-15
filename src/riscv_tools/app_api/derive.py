"""Update what follows from a change of the platform.

The app changes what the person chose; the addresses and sections that
follow from it are the Tools' to keep. A field the request itself wrote
is never touched.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from riscv_tools.app_api.bank_choice import (
    default_base,
    entry_address,
    generated_entries,
    has_banks,
)
from riscv_tools.app_api.yaml_doc import to_json, to_yaml
from riscv_tools.memory_map import evaluate
from riscv_tools.memory_map.banks import bank_step
from riscv_tools.new_project.layout import (
    Bank,
    instr_banks,
    reserved_bases,
    size_text,
)
from riscv_tools.new_project.platform_text import SDRAM, UART_SOURCES
from riscv_tools.new_project.target_data import Target

_CSR = ("zicsr", "zicntr", "zihpm")
_CHIPS = ("flash", SDRAM, "sram")


@dataclass
class Derivation:
    """The document being changed and what was derived in it.

    Parameters
    ----------
    document : Any
        The document, already with the changes of the request.
    before : dict of {str: Any}
        The document before them, as JSON.
    touched : tuple of tuple
        The paths the request wrote.
    target : Target
        The defaults of the target.
    """

    document: Any
    before: dict[str, Any]
    touched: tuple[tuple[str | int, ...], ...]
    target: Target
    derived: list[list[str]] = field(default_factory=list[list[str]])

    def wrote(self, *path: str) -> bool:
        """Tell whether the request wrote at or under a path."""
        return any(done[: len(path)] == path for done in self.touched)

    @property
    def after(self) -> dict[str, Any]:
        """The document as it is now, as JSON."""
        return cast("dict[str, Any]", to_json(self.document))

    def put(self, value: Any, *path: str) -> None:
        """Write a derived value, creating the mappings on the way."""
        node = self.document
        for key in path[:-1]:
            if key not in node:
                node[key] = to_yaml({})
            node = node[key]
        node[path[-1]] = to_yaml(value)
        self.derived.append(list(path))

    def drop(self, *path: str) -> None:
        """Remove a derived section when it is there."""
        node: Any = self.document
        for key in path[:-1]:
            node = node.get(key)
            if node is None:
                return
        if path[-1] in node:
            del node[path[-1]]
            self.derived.append(list(path))


def _segment(document: dict[str, Any], side: str) -> dict[str, Any]:
    """Give the first segment of a side of `memory`, or nothing.

    The first instruction memory holds the boot entry and the banks, and
    the first memory of a side holds its cache.
    """
    memory: dict[str, Any] = document.get("memory") or {}
    listed: list[Any] = memory.get(side) or []
    first: Any = listed[0] if listed else {}
    return cast("dict[str, Any]", first) if isinstance(first, dict) else {}


def _range(document: dict[str, Any], side: str) -> tuple[int, int] | None:
    """Give base and size of a side, None when it has neither.

    The data memories are one data memory, from the lowest base to the
    highest end, with the words of the host at the end of the highest
    memory; the instructions are the first memory, which holds the entry
    and the banks.
    """
    segment = _segment(document, side)
    if side == "data":
        return _data_range(document)
    base = segment.get("base")
    if base is None:
        base = default_base(document)
    if base is None or "size" not in segment:
        return None
    return int(evaluate(base)), int(evaluate(segment["size"]))


def _data_range(document: dict[str, Any]) -> tuple[int, int] | None:
    """Give base and size of the data memories, None when unknown.

    A base left out follows the end of the memory before it.
    """
    memory: dict[str, Any] = document.get("memory") or {}
    listed: list[dict[str, Any]] = memory.get("data") or []
    if not listed or any("size" not in item for item in listed):
        return None
    spans: list[tuple[int, int]] = []
    end: int | None = None
    for item in listed:
        base = item.get("base", end)
        if base is None:
            return None
        start = int(evaluate(base))
        end = start + int(evaluate(item["size"]))
        spans.append((start, end))
    low = min(start for start, _ in spans)
    return low, max(stop for _, stop in spans) - low


def _moved(change: Derivation, side: str) -> tuple[int, int] | None:
    """Give the new range of a side when it changed."""
    new = _range(change.after, side)
    return None if new == _range(change.before, side) else new


def _reserved(change: Derivation) -> None:
    """Move the words of the host with the end of the data memory."""
    new = _moved(change, "data")
    words: dict[str, Any] = change.after.get("reserved") or {}
    if new is None or change.wrote("reserved"):
        return
    for word, base in reserved_bases(*new).items():
        if word in words:
            change.put(f"0x{base:08X}", "reserved", word, "base")


def _flash(change: Derivation) -> None:
    """Move the entry and the banks with the instruction memory."""
    moved = _moved(change, "instructions")
    document = change.after
    segment = _segment(document, "instructions")
    step = bank_step(segment)
    # Uma troca de tipo pede setores maiores sem mudar base nem tamanho.
    listed: Any = cast(
        "dict[str, Any]", document.get("instr_banks") or {}
    ).get("banks")
    stale = isinstance(listed, list) and any(
        int(evaluate(bank[key])) % step
        for bank in cast("list[dict[str, Any]]", listed)
        for key in ("base", "size")
    )
    new = moved or (_range(document, "instructions") if stale else None)
    if new is None:
        return
    base, size = new
    if moved and "boot" in document and not change.wrote("boot"):
        change.put(f"0x{base:08X}", "boot", "entry")
    if not has_banks(document) or change.wrote("instr_banks"):
        return
    _banks(change, instr_banks(base, size, step))


def _banks(change: Derivation, banks: tuple[Bank, ...]) -> None:
    """Move the listed banks in place, keeping their layout."""
    listed: Any = change.document["instr_banks"]["banks"]
    wanted = {bank.name: bank for bank in banks}
    for entry in listed:
        bank = wanted.get(str(entry.get("name")))
        if bank is not None:
            entry["base"] = to_yaml(f"0x{bank.base:08X}")
            entry["size"] = to_yaml(size_text(bank.size))
    change.derived.append(["instr_banks", "banks"])


def _empty_flash(change: Derivation) -> None:
    """Drop a `flash` section that only names a region."""
    section: dict[str, Any] = change.after.get("instr_banks") or {}
    only_region = set(section) <= {"region", "banks"}
    if only_region and not change.wrote("instr_banks", "region"):
        change.drop("instr_banks")


def _bank_files(change: Derivation, banks: bool) -> None:
    """Add or remove the files of the banks in `generate`."""
    if change.wrote("generate"):
        return
    if not banks:
        change.drop("generate", "bank_specs")
        change.drop("generate", "banks_h")
        return
    generate: dict[str, Any] = change.after.get("generate") or {}
    if "specs" not in generate:
        return
    section: Any = change.document["generate"]
    entries = generated_entries(generate["specs"])
    # Logo depois de `specs`, onde o `new-project` os escreve.
    for offset, (key, value) in enumerate(entries.items(), start=1):
        section.pop(key, None)
        section.insert(list(section).index("specs") + offset, key, value)
        change.derived.append(["generate", key])


def _bank_switch(change: Derivation) -> None:
    """Follow the instruction banks when they turn on or off.

    Without banks the boot jumps to `boot.entry`, which is the base of
    the instruction memory; with them the same address is kept.
    """
    banks = has_banks(change.after)
    if banks == has_banks(change.before):
        return
    if not banks:
        _empty_flash(change)
    boot: dict[str, Any] = change.after.get("boot") or {}
    if boot and not change.wrote("boot"):
        entry = entry_address(change.after)
        if boot.get("entry") != entry:
            change.put(entry, "boot", "entry")
    _bank_files(change, banks)


def _needs_mem_clock(document: dict[str, Any]) -> bool:
    """Tell whether a memory of the platform takes the clock `mem`.

    The data memory does in the SDRAM; among several memories of a side,
    a chip does too.
    """
    memory: dict[str, Any] = document.get("memory") or {}
    listed: list[dict[str, Any]] = memory.get("instructions") or []
    chips = len(listed) > 1 and any(
        item.get("type") in (SDRAM, "flash") for item in listed
    )
    data: list[dict[str, Any]] = memory.get("data") or []
    if len(data) > 1:
        return chips or any(i.get("type") in (SDRAM, "sram") for i in data)
    return chips or _segment(document, "data").get("type") == SDRAM


def _mem_clock(change: Derivation) -> None:
    """Give the SDRAM its clock, and take it away without it."""
    old = _needs_mem_clock(change.before)
    new = _needs_mem_clock(change.after)
    if old == new or change.wrote("clocks"):
        return
    clock = change.target.clocks.get("mem")
    if new:
        if clock is not None:
            change.put({"mhz": clock.mhz}, "clocks", "mem")
    elif not _uses_chip(change.after):
        change.drop("clocks", "mem")


def _uses_chip(document: dict[str, Any]) -> bool:
    """Tell whether a memory is on a chip outside the FPGA."""
    memory: dict[str, Any] = document.get("memory") or {}
    return any(
        cast("dict[str, Any]", segment).get("type") in _CHIPS
        for side in ("instructions", "data")
        for segment in cast("list[Any]", memory.get(side) or [])
    )


def _extensions(document: dict[str, Any]) -> list[str]:
    """List the extensions of the core."""
    core: dict[str, Any] = document.get("core") or {}
    listed: list[Any] = core.get("extensions") or []
    return [str(name) for name in listed]


def _peripherals(document: dict[str, Any]) -> dict[str, Any]:
    """Give the `peripherals` of a document."""
    return cast("dict[str, Any]", document.get("peripherals") or {})


def _takes_interrupts(document: dict[str, Any]) -> bool:
    """Tell whether the core has CSRs and there is a CLINT."""
    csr = any(name.lower() in _CSR for name in _extensions(document))
    return csr and "CLINT" in _peripherals(document)


def _with_interrupts(names: list[str], wanted: bool) -> list[str]:
    """Add or remove the interrupt extensions of a list."""
    if not wanted:
        return [n for n in names if n not in ("Interrupts", "Sscofpmf")]
    added = ["Interrupts", "AccessFaults"]
    if any(name.lower() == "zihpm" for name in names):
        added.append("Sscofpmf")
    return names + [name for name in added if name not in names]


def _core_interrupts(change: Derivation, wanted: bool) -> None:
    """Add or remove the interrupt extensions of the core."""
    if change.wrote("core"):
        return
    names = _extensions(change.after)
    updated = _with_interrupts(names, wanted)
    if updated != names:
        change.put(updated, "core", "extensions")


def _sources(change: Derivation) -> list[dict[str, Any]]:
    """List the sources of the PLIC the peripherals allow."""
    document = change.after
    peripherals = _peripherals(document)
    section: dict[str, Any] = document.get("interrupts") or {}
    console = str(document.get("console", "jtag"))
    uart = {name for name, _ in UART_SOURCES.values()}
    kept = [
        item
        for item in cast("list[dict[str, Any]]", section.get("sources") or [])
        if item.get("name") not in uart
        and (item.get("name") != "FLASH" or "FLASH_CTRL" in peripherals)
    ]
    if "UART" not in peripherals or console not in UART_SOURCES:
        return kept
    name, number = UART_SOURCES[console]
    return [{"name": name, "id": number}, *kept]


def _interrupt_section(change: Derivation) -> None:
    """Keep the `interrupts` section as the platform allows."""
    document = change.after
    if change.wrote("interrupts"):
        return
    if "Interrupts" not in _extensions(document):
        change.drop("interrupts")
        return
    if "interrupts" not in document:
        change.put(change.target.mtime_hz, "interrupts", "mtime_hz")
    if "PLIC" not in _peripherals(document):
        change.drop("interrupts", "plic")
        change.drop("interrupts", "sources")
        return
    section: dict[str, Any] = document.get("interrupts") or {}
    if "plic" not in section:
        bits = change.target.plic_priority_bits
        change.put({"priority_bits": bits}, "interrupts", "plic")
    wanted = _sources(change)
    if wanted != section.get("sources", []):
        change.put(wanted, "interrupts", "sources")


def _interrupt_key(document: dict[str, Any]) -> tuple[Any, ...]:
    """Give what the interrupts of a platform follow from."""
    peripherals = _peripherals(document)
    return (
        _takes_interrupts(document),
        tuple(n in peripherals for n in ("PLIC", "UART", "FLASH_CTRL")),
        str(document.get("console", "jtag")),
    )


def _interrupts(change: Derivation) -> None:
    """Update the interrupts when what they follow from changed."""
    old = _interrupt_key(change.before)
    new = _interrupt_key(change.after)
    if old == new:
        return
    if old[0] != new[0]:
        _core_interrupts(change, new[0])
    _interrupt_section(change)


def _has_video(document: dict[str, Any]) -> bool:
    """Tell whether a peripheral drives the video output."""
    return any(
        isinstance(block, dict)
        and cast("dict[str, Any]", block).get("kind") == "video"
        for block in _peripherals(document).values()
    )


def _video(change: Derivation) -> None:
    """Keep `io.video` while there is a video peripheral."""
    old, new = _has_video(change.before), _has_video(change.after)
    if old == new or change.wrote("io"):
        return
    if new and "video" not in (change.after.get("io") or {}):
        change.put(change.target.video, "io", "video")
    elif not new:
        change.drop("io", "video")


_STEPS: tuple[Callable[[Derivation], None], ...] = (
    _reserved,
    _flash,
    _bank_switch,
    _mem_clock,
    _interrupts,
    _video,
)


def derive(change: Derivation) -> list[list[str]]:
    """Update what follows from the changes.

    Parameters
    ----------
    change : Derivation
        The changed document.

    Returns
    -------
    list of list of str
        The paths that were derived.
    """
    for step in _STEPS:
        step(change)
    return change.derived
