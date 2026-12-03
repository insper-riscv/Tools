"""Generic In-System Memory Content Editor primitives.

Shared by rom_writer/ram_zero/ram_dump/htif. Pure mechanism, no
policy: each of those modules decides WHICH instance/address/content
to use.
"""

from collections.abc import Sequence
from pathlib import Path

from riscv_tools.jtag import JtagLink, run_tcl

_WORD_BITS = 32


def write_full(link: JtagLink, instance: int, mif_path: Path) -> None:
    """Overwrite a memory instance's ENTIRE depth from a .mif.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    instance : int
        In-System Memory Content Editor instance index of the target
        memory (Quartus assigns these in declaration order in the
        project).
    mif_path : Path
        Path to the .mif whose content replaces the instance's entire
        depth.

    Returns
    -------
    None
    """
    run_tcl(link, "write_full.tcl", instance, mif_path)


def write_full_multi(
    link: JtagLink, instances: Sequence[int], mif_path: Path
) -> None:
    """Overwrite the entire depth of several instances from one .mif.

    Writes every instance in one JTAG session instead of one
    write_full() call each, which avoids the open and close overhead
    when a memory is duplicated across instances that must hold the same
    content (see rom_writer.write_rom).

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    instances : sequence of int
        In-System Memory Content Editor instance indices to write,
        every one gets the exact same content, in order.
    mif_path : Path
        Path to the .mif whose content replaces each instance's entire
        depth.

    Returns
    -------
    None
    """
    run_tcl(link, "write_full_multi.tcl", mif_path, *instances)


def write_word(
    link: JtagLink, instance: int, word_offset: int, value: int
) -> None:
    """Overwrite exactly one word, leaving the rest untouched.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    instance : int
        In-System Memory Content Editor instance index of the target
        memory.
    word_offset : int
        Word address (not byte address) to write.
    value : int
        32-bit unsigned value to write at word_offset.

    Returns
    -------
    None
    """
    run_tcl(link, "write_word.tcl", instance, word_offset, value)


def read_words(
    link: JtagLink, instance: int, word_offset: int, word_count: int = 1
) -> list[int]:
    """Read N contiguous words from a memory instance.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to read from.
    instance : int
        In-System Memory Content Editor instance index of the target
        memory.
    word_offset : int
        Word address (not byte address) of the first word to read.
    word_count : int, optional
        How many contiguous words to read, starting at word_offset.
        Defaults to 1.

    Returns
    -------
    list of int
        The word_count values read, in address order (word_offset
        first).

    Raises
    ------
    RuntimeError
        The tcl script's output didn't contain the expected "WORDS="
        reply line.
    """
    result = run_tcl(link, "read_words.tcl", instance, word_offset, word_count)
    for line in result.stdout.splitlines():
        if line.startswith("WORDS="):
            return _decode_words(line.split("=", 1)[1].split(), word_count)
    raise RuntimeError(
        f"read_words.tcl produced no WORDS= line:\n{result.stdout}"
    )


def _decode_words(tokens: list[str], word_count: int) -> list[int]:
    """Decode the words the memory editor returns.

    The editor answers with strings of bits, one bit per character, in
    which several words come glued together with the highest address
    first. Any other reply is read as one decimal number per word.

    Parameters
    ----------
    tokens : list of str
        The values of the `WORDS=` line.
    word_count : int
        How many words were asked for.

    Returns
    -------
    list of int
        The words in address order.

    Raises
    ------
    RuntimeError
        The reply does not hold `word_count` words.
    """
    packed = bool(tokens) and all(
        set(token) <= {"0", "1"} and len(token) % _WORD_BITS == 0
        for token in tokens
    )
    if packed:
        bits = "".join(tokens)
        words = [
            int(bits[start : start + _WORD_BITS], 2)
            for start in range(len(bits) - _WORD_BITS, -1, -_WORD_BITS)
        ]
    else:
        words = [int(token) for token in tokens]
    if len(words) != word_count:
        raise RuntimeError(
            f"the memory editor returned {len(words)} words, not {word_count}"
        )
    return words


def dump(link: JtagLink, instance: int, out_mif: Path) -> None:
    """Save a memory instance's entire content to a .mif.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to read from.
    instance : int
        In-System Memory Content Editor instance index of the target
        memory.
    out_mif : Path
        Path to write the .mif to (overwritten if it already exists).

    Returns
    -------
    None
    """
    run_tcl(link, "dump_mem.tcl", instance, out_mif)
