"""Where a project's RAM lives, and how the host reaches it over JTAG.

A RAM inside the FPGA is a memory instance of the In-System Memory
Content Editor, named by its instance index (an int). A RAM outside the
FPGA, such as the SDRAM or the SRAM, is reached through its debug port
(SdramDebugRam). A RAM made of several memories, or in a SRAM shared
with the instructions, is listed in memory.ram_segments and reached part
by part (SegmentedRam). Callers take a RamTarget and work with any of
them. Word offsets count from the RAM base (memory.ram_base).
"""

import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

from riscv_tools import mem_edit, mem_validator, sdram_debug, sdram_windows
from riscv_tools.bin_to_image import mif_text
from riscv_tools.jtag import JtagLink

_WORD = 4


@dataclass(frozen=True)
class SdramDebugRam:
    """The RAM is a chip reached through its JTAG debug port.

    Parameters
    ----------
    chip_words : int, optional
        The word of the chip where the RAM starts (its window offset
        over 4); 0 when the RAM is the whole chip or starts it.
    instance : int, optional
        The Virtual JTAG instance of the debug port; None keeps the one
        of the link.
    """

    chip_words: int = 0
    instance: int | None = None


@dataclass(frozen=True)
class RamPart:
    """One memory of a SegmentedRam.

    Parameters
    ----------
    first : int
        Word offset from the RAM base where the memory starts.
    words : int
        Its words.
    target : int, SdramDebugRam or None
        How it is reached; None for a memory kept in logic, which
        JTAG does not reach.
    """

    first: int
    words: int
    target: int | SdramDebugRam | None


@dataclass(frozen=True)
class SegmentedRam:
    """The RAM is several memories, with holes between them allowed.

    Parameters
    ----------
    parts : tuple of RamPart
        The memories, in address order. A word that no memory holds
        (a hole) is outside the RAM for the host.
    """

    parts: tuple[RamPart, ...]


RamTarget = int | SdramDebugRam | SegmentedRam


def debug_link(link: JtagLink, target: SdramDebugRam) -> JtagLink:
    """Point the link at the debug port of a target.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip.
    target : SdramDebugRam
        The chip.

    Returns
    -------
    JtagLink
        The link with the instance of the target, when it names one.
    """
    if target.instance is None:
        return link
    return replace(link, sdram_instance=target.instance)


def spans(
    target: SegmentedRam, word_offset: int, word_count: int
) -> Iterator[tuple[RamPart, int, int]]:
    """Split a run of words among the memories that hold it.

    Parameters
    ----------
    target : SegmentedRam
        The memories.
    word_offset : int
        Word offset from the RAM base of the first word.
    word_count : int
        How many words.

    Yields
    ------
    tuple of (RamPart, int, int)
        The memory, the first word counted from its start and how many.

    Raises
    ------
    ValueError
        A word is outside every memory.
    """
    end = word_offset + word_count
    for part in target.parts:
        low = max(word_offset, part.first)
        high = min(end, part.first + part.words)
        overlaps = low < high
        if overlaps and low == word_offset:
            yield part, low - part.first, high - low
            word_offset = high
    if word_offset < end:
        raise ValueError(
            f"word {word_offset:#x} is outside the data region: no data "
            "memory "
            "holds it (a hole between memories)"
        )


def reachable(part: RamPart) -> int | SdramDebugRam:
    """Give how the host reaches one memory of a SegmentedRam.

    Parameters
    ----------
    part : RamPart
        The memory.

    Returns
    -------
    int or SdramDebugRam
        Its target.

    Raises
    ------
    ValueError
        The memory is kept in logic (memory.data storage: lut).
    """
    if part.target is None:
        raise ValueError(
            f"the data memory at word {part.first:#x} of the data "
            "region is kept in "
            "logic (storage: lut) and JTAG cannot reach it"
        )
    return part.target


def _segment(cfg: dict[str, Any], link: JtagLink | None, raw: Any) -> RamPart:
    """Read one entry of memory.ram_segments."""
    first = (int(raw["base"]) - int(cfg["memory"]["ram_base"])) // _WORD
    words = int(raw["size"]) // _WORD
    if raw["backend"] == "lut":
        return RamPart(first, words, None)
    if raw["backend"] == "sdram_debug":
        chip = SdramDebugRam(int(raw["chip_word"]), int(raw["instance"]))
        return RamPart(first, words, chip)
    if link is None:
        raise ValueError("a data memory instance needs the JTAG link")
    named = {"quartus": {"ram_mem_name": raw["name"]}}
    return RamPart(first, words, mem_edit.ram_instance(link, named))


def _segmented(
    cfg: dict[str, Any], link: JtagLink | None
) -> SegmentedRam | None:
    """Give the target of a RAM listed memory by memory."""
    memory = cast("dict[str, Any]", cfg.get("memory") or {})
    listed = cast("list[Any]", memory.get("ram_segments") or [])
    if not listed:
        return None
    found = [_segment(cfg, link, raw) for raw in listed]
    return SegmentedRam(tuple(sorted(found, key=lambda part: part.first)))


def target_from_config(
    cfg: dict[str, Any], link: JtagLink | None = None
) -> RamTarget:
    """Pick how to reach the RAM from a project's merged config.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config; quartus.ram_backend is "ismce" (the
        default, a memory instance of the FPGA given by
        quartus.ram_mem_name, or by quartus.ram_mem_instance when no
        name is set) or "sdram_debug". With memory.ram_segments the
        list decides, and quartus is not read.
    link : JtagLink, optional
        Which JTAG cable/chip to ask for the instances; needed only
        when the RAM is given by name.

    Returns
    -------
    int, SdramDebugRam or SegmentedRam
        The ISMCE instance index of the RAM, SdramDebugRam, or the
        parts of memory.ram_segments.

    Raises
    ------
    ValueError
        quartus.ram_backend is not one of the two backends, or the RAM
        is given by name and no link was passed, or the data memory is
        kept in logic (memory.ram_storage).
    mem_edit.MemNameError
        The name of the RAM is not on the board.
    """
    memory = cast("dict[str, Any]", cfg.get("memory") or {})
    if memory.get("ram_storage") == "lut":
        raise ValueError(
            "the data memory is kept in logic (memory.data storage: lut) "
            "and JTAG cannot reach it: tests, tohost, ram load, dump and "
            "zero need storage: block"
        )
    segmented = _segmented(cfg, link)
    if segmented is not None:
        return segmented
    quartus = cfg["quartus"]
    backend = quartus.get("ram_backend", "ismce")
    if backend == "sdram_debug":
        window = sdram_windows.windows_from_config(cfg).get("RAM")
        return SdramDebugRam(0 if window is None else window.offset // 4)
    if backend == "ismce":
        if quartus.get("ram_mem_name") and link is None:
            raise ValueError("quartus.ram_mem_name needs the JTAG link")
        return mem_edit.ram_instance(cast(JtagLink, link), cfg)
    raise ValueError(
        "quartus.ram_backend must be 'ismce' or 'sdram_debug', "
        f"not {backend!r}"
    )


def read_words(
    link: JtagLink, target: RamTarget, word_offset: int, word_count: int = 1
) -> list[int]:
    """Read contiguous words of the RAM.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to read from.
    target : RamTarget
        How the RAM is reached.
    word_offset : int
        Word offset from the base of the RAM of the first word.
    word_count : int, optional
        How many contiguous words to read. Defaults to 1.

    Returns
    -------
    list of int
        The values read, in address order.
    """
    if isinstance(target, SegmentedRam):
        found: list[int] = []
        for part, first, count in spans(target, word_offset, word_count):
            found += read_words(link, reachable(part), first, count)
        return found
    if isinstance(target, SdramDebugRam):
        return sdram_debug.read_words(
            debug_link(link, target),
            target.chip_words + word_offset,
            word_count,
        )
    return mem_edit.read_words(link, target, word_offset, word_count)


def write_word(
    link: JtagLink, target: RamTarget, word_offset: int, value: int
) -> None:
    """Write one word of the RAM.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    target : RamTarget
        How the RAM is reached.
    word_offset : int
        Word offset from the base of the RAM.
    value : int
        32-bit unsigned value to write.

    Returns
    -------
    None
    """
    if isinstance(target, SegmentedRam):
        for part, first, _ in spans(target, word_offset, 1):
            write_word(link, reachable(part), first, value)
    elif isinstance(target, SdramDebugRam):
        sdram_debug.write_word(
            debug_link(link, target), target.chip_words + word_offset, value
        )
    else:
        mem_edit.write_word(link, target, word_offset, value)


def _patch_instance(
    link: JtagLink, instance: int, first: int, words: Sequence[int]
) -> None:
    """Rewrite a memory instance with some words changed.

    The editor writes one word per session, so a block goes by reading
    the whole instance and writing it back once.
    """
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "ram.mif"
        mem_edit.dump(link, instance, image)
        content = mem_validator.parse_mif_words(image)
        content |= dict(enumerate(words, start=first))
        depth = max(content) + 1
        lines = [
            f"    {i:04X} : {content.get(i, 0):08X};" for i in range(depth)
        ]
        image.write_text(mif_text(depth, lines), "utf-8")
        mem_edit.write_full(link, instance, image)


def write_words(
    link: JtagLink,
    target: RamTarget,
    word_offset: int,
    words: Sequence[int],
) -> None:
    """Write contiguous words of the RAM.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    target : RamTarget
        How the RAM is reached.
    word_offset : int
        Word offset from the base of the RAM of the first word.
    words : sequence of int
        The 32-bit values, in address order.
    """
    if isinstance(target, SegmentedRam):
        done = 0
        for part, first, count in spans(target, word_offset, len(words)):
            write_words(
                link, reachable(part), first, words[done : done + count]
            )
            done += count
    elif isinstance(target, SdramDebugRam):
        sdram_debug.load_words(
            debug_link(link, target), target.chip_words + word_offset, words
        )
    else:
        _patch_instance(link, target, word_offset, words)


def sparse_mif_words(
    link: JtagLink, target: RamTarget, words: Sequence[int], out_mif: Path
) -> None:
    """Save only the given words of the RAM to a .mif.

    A RAM of 64 MB cannot be dumped whole over JTAG, and a golden checks
    a few words. The file has one line per word, which mem_validator
    reads like any other dump.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to read from.
    target : RamTarget
        How the RAM is reached.
    words : sequence of int
        Word offsets to save (any order, repeats allowed).
    out_mif : Path
        Path to write the .mif to (overwritten if it already exists).

    Returns
    -------
    None
    """
    ordered = sorted(set(words))
    values: dict[int, int] = {}
    start = 0
    while start < len(ordered):
        end = start
        while end + 1 < len(ordered) and ordered[end + 1] == ordered[end] + 1:
            end += 1
        run = ordered[start : end + 1]
        values |= dict(
            zip(run, read_words(link, target, run[0], len(run)), strict=True)
        )
        start = end + 1
    lines = [
        "WIDTH=32;",
        f"DEPTH={len(ordered)};",
        "ADDRESS_RADIX=HEX;",
        "DATA_RADIX=HEX;",
        "CONTENT BEGIN",
        *[
            f"  {offset:X} : {value:08X};"
            for offset, value in sorted(values.items())
        ],
        "END;",
    ]
    out_mif.write_text("\n".join(lines) + "\n")
