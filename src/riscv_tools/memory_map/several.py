"""Check what several memories of a side need from the map.

The limits of each segment are of `riscv_tools.memory_map.segments`,
which refuses them while reading. These are the ones that depend on the
memory choice, which `--memory` may change: what the range decoder of
the top and the SoC around it need.

The router of the SoC covers the whole set, so the limit of the window
of one memory does not apply to them (see `memory.problems`).
"""

from typing import Any

from riscv_tools.memory_map import memory as memory_choice
from riscv_tools.memory_map.core import Mismatch, platform_dict
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.parts import data_parts, parts, sdram_part

# O decodificador conta a primeira base em KiB.
_KIB = 1024
# As palavras que o hospedeiro e o programa dividem, na última memória
# de dados, onde também fica a pilha.
_HOST_WORDS = ("tohost", "fromhost", "stdout")


def _decoder_details(
    choice: memory_choice.Memory, platform: dict[str, Any]
) -> list[str]:
    """List what the range decoder needs and the platform lacks."""
    rom = memory_choice.region_span(platform, "rom")
    wide = 1 << (memory_choice.MAX_WINDOW_BITS - 20)
    checks = (
        (
            platform.get("target") == "asic",
            "an ASIC platform has one instruction memory only",
        ),
        (
            rom is not None and rom[1] % _KIB != 0,
            "the first instruction memory starts on a 1 KiB bound",
        ),
        (
            not choice.rom_external,
            "several instruction memories need the ROM on the bus",
        ),
        (
            rom is not None and memory_choice.window_bits(rom, None) is None,
            "the instruction memories do not fit one aligned "
            f"{wide} MiB window",
        ),
        # A ponte da SDRAM só troca o dado na borda do avanço, e a busca
        # sem cache o toma na borda do ready. A SRAM, de mesmo contrato,
        # é de `riscv_tools.memory_map.sram_split`.
        (
            not choice.has_icache and sdram_part(platform) is not None,
            "several instruction memories with one in the sdram need the "
            "instruction cache (memory.instructions[0].cache)",
        ),
    )
    return [detail for wrong, detail in checks if wrong]


def _host_words(platform: dict[str, Any]) -> list[str]:
    """List the host words that sit in a RAM before the last memory."""
    listed = data_parts(platform)
    first, last = listed[0], listed[-1]
    reserved = platform_dict(platform, "reserved")
    return [
        f"reserved.{word} is not in the last data memory, which starts at "
        f"{last.base:#x} and holds the host words and the stack"
        for word in _HOST_WORDS
        if word in reserved
        and first.base <= evaluate(reserved[word]["base"]) < last.base
    ]


def _data_details(
    choice: memory_choice.Memory, platform: dict[str, Any]
) -> list[str]:
    """List what the RAM range decoders need and the platform lacks."""
    ram = memory_choice.region_span(platform, "ram")
    wide = 1 << (memory_choice.MAX_WINDOW_BITS - 20)
    checks = (
        (
            platform.get("target") == "asic",
            "an ASIC platform has one data memory only",
        ),
        (
            ram is not None and ram[1] % _KIB != 0,
            "the first data memory starts on a 1 KiB bound",
        ),
        (
            not choice.ram_external,
            "several data memories need the RAM on the bus",
        ),
        (
            ram is not None and memory_choice.window_bits(None, ram) is None,
            f"the data memories do not fit one aligned {wide} MiB window",
        ),
    )
    return [d for wrong, d in checks if wrong] + _host_words(platform)


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Check several memories of a side against the memory choice.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of Mismatch
        A `--memory` that takes a side with several memories off the
        bus, an ASIC target, whose top has no decoder, a first base that
        is not a multiple of 1 KiB, an envelope that does not fit one
        aligned window, a SDRAM among the instruction memories without
        the instruction cache and a host word before the last data
        memory; empty with one memory per side, or when the choice is
        missing or malformed, which `memory` reports.
    """
    if not (parts(platform) or data_parts(platform)):
        return []
    choice, found = memory_choice.read(platform)
    if choice is None or found:
        return []
    details = _decoder_details(choice, platform) if parts(platform) else []
    if data_parts(platform):
        details += _data_details(choice, platform)
    return [Mismatch("memory", "", detail) for detail in details]
