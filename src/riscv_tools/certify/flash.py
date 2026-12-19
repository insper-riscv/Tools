"""Build the instruction stub and the SDRAM image of the board."""

from pathlib import Path
from typing import Any

from riscv_tools import (
    bin_to_image,
    flash_image,
    rom_writer,
)
from riscv_tools.certify.segments import load_segments, region_image
from riscv_tools.certify.symbols import elf_symbol
from riscv_tools.jtag import JtagLink

_FENCE_I = 0x0000100F


_JR_T0 = 0x00028067


_LUI_OPCODE = 0x37


_LOW_12_BITS = 0xFFF


_HIGH_20_BITS = 0xFFFFF000


# Bytes da palavra HTIF tohost, que a imagem deixa zerados.
_TOHOST_BYTES = 8


_ADDRESS_SPACE = 1 << 32


class ElfDoesNotFitError(ValueError):
    """An ELF does not fit where the board would load it."""


def flash_stub_words(sdram_base: int) -> list[int]:
    """Return the stub that sends the core to the SDRAM ELF.

    Parameters
    ----------
    sdram_base : int
        First address of the SDRAM, 4 KiB aligned.

    Returns
    -------
    list of int
        `fence.i`, `lui t0, base` and `jr t0`.
    """
    if sdram_base & _LOW_12_BITS:
        raise ValueError(
            f"the SDRAM base {sdram_base:#x} is not 4 KiB aligned"
        )
    lui_t0 = (sdram_base & _HIGH_20_BITS) | (5 << 7) | _LUI_OPCODE
    return [_FENCE_I, lui_t0, _JR_T0]


def image_words(
    elf: Path, sdram_base: int, region_words: int | None = None
) -> list[int]:
    """Return the words of the ELF image that starts at the SDRAM base.

    Parameters
    ----------
    elf : Path
        The ACT4 ELF of the SDRAM target.
    sdram_base : int
        First address of the SDRAM.
    region_words : int, optional
        Words of the SDRAM that the ELF may use; no limit when
        omitted.

    Returns
    -------
    list of int
        The 32-bit words from `sdram_base` to the last byte of the ELF,
        little-endian, zero padded to a whole word, with the 8 bytes of
        `tohost` clear.

    Raises
    ------
    ElfDoesNotFitError
        A segment ends after the region or `tohost` is outside it.
    """
    tohost = elf_symbol(elf, "tohost")
    segments = load_segments(elf)
    if region_words is not None:
        _check_region(segments, tohost, sdram_base, region_words * 4)
    # O conteúdo de tohost no ELF contaria como o resultado dele.
    image = region_image(
        _without(segments, tohost, tohost + _TOHOST_BYTES),
        sdram_base,
        _ADDRESS_SPACE,
    )
    image += bytes(-len(image) % 4)
    return [
        int.from_bytes(image[i : i + 4], "little")
        for i in range(0, len(image), 4)
    ]


def _check_region(
    segments: list[tuple[int, bytes]], tohost: int, base: int, size: int
) -> None:
    """Refuse an ELF that the region of `size` bytes cannot hold."""
    end = base + size
    last = max((addr + len(data) for addr, data in segments), default=base)
    if last > end:
        raise ElfDoesNotFitError(
            f"the ELF ends at {last:#x}, the SDRAM region at {end:#x} "
            "(act.sdram_region_bytes)"
        )
    if not base <= tohost <= end - 4:
        raise ElfDoesNotFitError(
            f"tohost {tohost:#x} is outside the SDRAM region "
            f"{base:#x} to {end:#x} (act.sdram_region_bytes)"
        )


def _without(
    segments: list[tuple[int, bytes]], start: int, end: int
) -> list[tuple[int, bytes]]:
    """Cut the bytes of `[start, end)` out of the segments."""
    kept: list[tuple[int, bytes]] = []
    for address, contents in segments:
        head = contents[: max(start - address, 0)]
        tail = contents[max(end - address, 0) :]
        if head:
            kept.append((address, head))
        if tail:
            kept.append((max(address, end), tail))
    return kept


def write_flash_stub(
    link: JtagLink,
    cfg: dict[str, Any],
    build_dir: Path,
    sdram_base: int,
    root: Path | None = None,
) -> bool:
    """Write the stub into the instruction memory over JTAG.

    The instruction memory is written the way
    `quartus.instr_write_method` says: the memory editor or the JTAG
    loader of the instruction memory.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    cfg : dict of {str: Any}
        The merged project config: memory.instr_base, memory.instr_words
        and quartus.instr_mem_instances.
    build_dir : Path
        Where the scratch image files go.
    sdram_base : int
        First address of the SDRAM.
    root : Path, optional
        The project root, where "nor_program" finds the programmer; the
        current directory when omitted.

    Returns
    -------
    bool
        True when the write restarted the core by itself (the JTAG
        loader), so the caller must not pulse `fromhost`.
    """
    stub = b"".join(
        w.to_bytes(4, "little") for w in flash_stub_words(sdram_base)
    )
    bin_path = build_dir / "flash_stub.bin"
    mif_path = build_dir / "flash_stub.mif"
    bin_path.write_bytes(stub)
    # The instruction memory is addressed raw by the instruction bus, so
    # the stub sits at the word index of memory.instr_base, where the
    # boot memory jumps to (the same padding `compile` gives an image).
    origin = int(cfg["memory"].get("instr_origin") or 0)
    pad_words = (int(cfg["memory"]["instr_base"]) - origin) // 4
    bin_to_image.bin_to_mif(
        bin_path,
        mif_path,
        depth=pad_words + int(cfg["memory"]["instr_words"]),
        pad_words=pad_words,
    )
    return rom_writer.write_rom_configured(link, cfg, mif_path, root)


_HEADER_SIZE = flash_image.HEADER_SIZE


_JALR_X0_T0 = 0x00028067


def bank_stub_words(entry: int) -> list[int]:
    """Return the payload of the bank that sends the core to an ELF.

    Parameters
    ----------
    entry : int
        Address of the first instruction of the ELF.

    Returns
    -------
    list of int
        `lui t0, hi(entry)` and `jalr x0, lo(entry)(t0)`, with the
        carry of the sign of the low 12 bits in the high part.
    """
    high = (entry + 0x800) & _HIGH_20_BITS
    low = entry - high
    lui_t0 = high | (5 << 7) | _LUI_OPCODE
    jalr = _JALR_X0_T0 | ((low & _LOW_12_BITS) << 20)
    return [lui_t0, jalr]


def bank_image(
    cfg: dict[str, Any], code: bytes, entry: int, bank: str | None = None
) -> tuple[bytes, int]:
    """Wrap the code of an ELF in a valid instruction bank.

    The boot memory of a platform with `instr_banks.banks` jumps only to
    a bank whose header page is valid. The bank here holds a
    two-instruction payload that jumps to `entry`, and the code of the
    ELF follows at `entry`, outside the payload that the header
    checksums, so the ELF may use the whole instruction memory instead
    of one bank.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config; uses `instr_banks.banks`.
    code : bytes
        The code of the ELF as it sits from `entry`.
    entry : int
        Address of the first byte of `code`, after the header page and
        the payload of the bank.
    bank : str, optional
        Name of the bank; the first one when omitted.

    Returns
    -------
    tuple of (bytes, int)
        The image and the address of its first byte.

    Raises
    ------
    ValueError
        The platform has no bank, the bank is unknown or `entry` falls
        inside the header page or the payload.
    """
    flash_cfg: dict[str, Any] = cfg.get("instr_banks") or {}
    banks: list[dict[str, Any]] = flash_cfg.get("banks") or []
    if not banks:
        raise ValueError("the platform map has no instr_banks.banks")
    chosen = [b for b in banks if bank in (None, str(b["name"]))]
    if not chosen:
        raise ValueError(f"the platform map has no bank {bank}")
    base = int(chosen[0]["base"])
    payload = b"".join(w.to_bytes(4, "little") for w in bank_stub_words(entry))
    head = flash_image.pack(payload, 1, int(chosen[0]["size"]))
    if entry < base + len(head):
        raise ValueError(
            f"the entry {entry:#x} is inside the header and the payload "
            f"of the bank at {base:#x}"
        )
    gap = bytes(entry - base - len(head))
    return head + gap + code, base
