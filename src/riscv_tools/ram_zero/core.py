"""Clear every word of a data memory instance over JTAG."""

import sys
import tempfile
from pathlib import Path

from riscv_tools import mem_edit, ram_target, sdram_debug
from riscv_tools.bin_to_image import mif_text
from riscv_tools.jtag import JtagLink


def _blank_mif(depth: int) -> Path:
    """Build a full-depth all-zero .mif.

    mem_edit.write_full always overwrites the whole instance, so
    "zero it" just means "write this" rather than needing a dedicated
    zeroing primitive on the Quartus side.

    Parameters
    ----------
    depth : int
        Word depth of the target memory instance; the .mif covers
        addresses [0, depth), all zero.

    Returns
    -------
    Path
        Path to a newly created temp file holding the .mif content.
        Caller is responsible for deleting it.
    """
    text = mif_text(depth, [f"    [0000..{depth - 1:04X}] : 00000000;"])
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".mif", delete=False, encoding="utf-8"
    ) as f:
        f.write(text)
    return Path(f.name)


def zero_ram(
    link: JtagLink, data_mem_instance: ram_target.RamTarget, data_words: int
) -> None:
    """Clear every word of data memory over JTAG, without reprogramming.

    Useful between runs when the program's own restart path does not
    clear the data memory, such as a memory test that compares all of
    it.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    data_mem_instance : RamTarget
        How the data memory is reached: an instance index, SdramDebugRam
        for a chip, or the parts of a SegmentedRam.
    data_words : int
        Word depth of the data memory; every word in [0, data_words) is
        cleared.

    Returns
    -------
    None
    """
    if isinstance(data_mem_instance, ram_target.SegmentedRam):
        for part in data_mem_instance.parts:
            if part.target is None:
                # A memória em lógica só zera ao programar o FPGA.
                print(
                    f"ram zero: the memory at word {part.first:#x} is kept "
                    "in logic (storage: lut) and was not zeroed",
                    file=sys.stderr,
                )
                continue
            zero_ram(link, part.target, part.words)
        return
    if isinstance(data_mem_instance, ram_target.SdramDebugRam):
        sdram_debug.fill(
            ram_target.debug_link(link, data_mem_instance),
            data_mem_instance.chip_words,
            data_words,
            0,
        )
        return
    blank = _blank_mif(data_words)
    try:
        mem_edit.write_full(link, data_mem_instance, blank)
    finally:
        blank.unlink(missing_ok=True)
