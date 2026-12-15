"""Load new instructions into a programmed board over JTAG."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from riscv_tools import (
    flash_image,
    flash_load,
    flash_loader,
    instruction_images,
    mem_edit,
    mem_validator,
    nor_program,
    sdram_windows,
)
from riscv_tools.bin_to_image import mif_text
from riscv_tools.jtag import JtagLink

MEM_EDIT = "mem_edit"
JTAG_LOADER = "jtag_loader"
NOR_PROGRAM = "nor_program"
SDRAM_DEBUG = "sdram_debug"
METHODS = (MEM_EDIT, JTAG_LOADER, NOR_PROGRAM, SDRAM_DEBUG)


def method_from_config(cfg: dict[str, Any]) -> str:
    """Pick how the instructions are written, from the config.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config; uses quartus.instr_write_method.

    Returns
    -------
    str
        "mem_edit" (the In-System Memory Content Editor, the default) or
        "jtag_loader" (the instruction memory loader of the Memory
        repository) or "nor_program" (a program the host leaves in the
        SDRAM writes the bank of the NOR chip, see nor_program). or
        "sdram_debug" (the instruction memory is a window of the SDRAM,
        written through its debug port with the core held, see
        flash_load).

    Raises
    ------
    ValueError
        The key holds something else.
    """
    method = cfg["quartus"].get("instr_write_method", MEM_EDIT)
    if method not in METHODS:
        raise ValueError(
            f"quartus.instr_write_method is {method!r}, expected one of "
            f"{', '.join(METHODS)}"
        )
    return str(method)


def mif_words(mif_path: Path) -> list[int]:
    """Read a .mif into the list of its words, from address 0.

    Parameters
    ----------
    mif_path : Path
        Path to the .mif.

    Returns
    -------
    list of int
        One value per word up to the last one the file defines; the
        addresses the file leaves out are zero.
    """
    parsed = mem_validator.parse_mif_words(mif_path)
    return [parsed.get(i, 0) for i in range(max(parsed, default=-1) + 1)]


def write_rom(
    link: JtagLink,
    instr_mem_instances: Sequence[int],
    mif_path: Path,
    method: str = MEM_EDIT,
    *,
    restart: bool = True,
) -> bool:
    """Load new instructions into a programmed board over JTAG.

    With the "mem_edit" method it pairs with htif.pulse_fromhost to make
    the core jump back to _start and run the image (see crt0.S in the
    consuming project). With "jtag_loader" the loader halts the core,
    writes the single instruction memory copy, checks it and releases
    the core, which restarts from the boot memory by itself.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    instr_mem_instances : sequence of int
        In-System Memory Content Editor instance indices of the
        instruction memory (quartus.instr_mem_instances). Every instance
        gets the same content, in order, so an instruction memory
        duplicated into several BRAMs stays in sync. Unused by the
        "jtag_loader" method.
    mif_path : Path
        Path to the .mif whose content replaces the instruction memory.
    method : str, optional
        "mem_edit" (default) or "jtag_loader".
    restart : bool, optional
        With "jtag_loader", release the core after the check. Defaults
        to True. With False it stays halted until
        flash_loader.release is called.

    Returns
    -------
    bool
        True when the core was released and restarts by itself, so the
        caller must not pulse fromhost; False when it must.

    Raises
    ------
    ValueError
        The method is "mem_edit" and instr_mem_instances is empty.
    """
    if method == JTAG_LOADER:
        flash_loader.load_image(link, mif_words(mif_path), restart=restart)
        return restart
    # A memória de instruções de uma só cópia não é instância do editor:
    # a lista vazia é válida na configuração, mas só o carregador JTAG
    # sabe gravá-la.
    if not instr_mem_instances:
        raise ValueError(
            "the In-System Memory Content Editor has no instance of the "
            "instruction memory to write (quartus.instr_mem_instances is "
            "empty); set quartus.instr_write_method to jtag_loader"
        )
    mem_edit.write_full_multi(link, instr_mem_instances, mif_path)
    return False


def write_rom_configured(
    link: JtagLink,
    cfg: dict[str, Any],
    mif_path: Path,
    root: Path | None = None,
) -> bool:
    """Write the instructions the way the project config asks.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    cfg : dict of {str: Any}
        The merged project config; uses quartus.instr_write_method and,
        for "mem_edit", quartus.instr_mem_names or
        quartus.instr_mem_instances (an empty list is valid, the
        instruction memory of a single copy is not an editor instance,
        but only "jtag_loader" can write it).
    mif_path : Path
        Path to the .mif whose content replaces the instruction memory.
    root : Path, optional
        The project root, where "nor_program" finds the programmer;
        the current directory when omitted.

    Returns
    -------
    bool
        As write_rom: True when the core restarted by itself.

    Raises
    ------
    ValueError
        The method is "mem_edit" and the instruction memory has no
        editor instance.
    """
    method = method_from_config(cfg)
    memory = cast("dict[str, Any]", cfg.get("memory") or {})
    if "sram_code" in memory:
        remaining = _write_sram_code(link, cfg, mif_path)
        if remaining is None:
            return True
        mif_path = remaining
    if "instr_first_end" in memory:
        end = int(memory["instr_first_end"])
        end -= int(memory.get("instr_origin") or 0)
        mif_path = instruction_images.first_only(mif_path, end)
    if method == NOR_PROGRAM:
        return write_nor(link, cfg, mif_path, root or Path())
    if method == SDRAM_DEBUG:
        return write_sdram_flash(link, cfg, mif_path)
    # O carregador não usa o editor: não lista a placa à toa.
    instances = (
        [] if method == JTAG_LOADER else mem_edit.rom_instances(link, cfg)
    )
    return write_rom(link, instances, mif_path, method)


def write_nor(
    link: JtagLink, cfg: dict[str, Any], mif_path: Path, root: Path
) -> bool:
    """Write an instruction `.mif` into bank A of the NOR chip.

    The core is left parked in `rv32_wait_restart`, so the caller pulses
    `fromhost` to start the new program.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    cfg : dict of {str: Any}
        The merged project config; the programmer was built by
        `compile` into `<build_dir>/nor_programmer/nor_programmer.bin`,
        relative to `root`.
    mif_path : Path
        The `.mif` of the instruction memory, the bank image at
        `memory.instr_base`.
    root : Path
        The project root.

    Returns
    -------
    bool
        False: the core does not restart by itself.

    Raises
    ------
    RuntimeError
        The programmer did not report success.
    """
    memory = cfg["memory"]
    origin = int(memory.get("instr_origin") or 0)
    image = nor_program.load_bank_image(
        mif_words(mif_path), int(memory["instr_base"]) - origin
    )
    if cfg.get("flash_image", {}).get("bank", "A") != "A":
        raise ValueError("nor_program writes bank A of the NOR chip")
    dest = int(memory["instr_base"])
    programmer = (
        root
        / cfg["paths"]["build_dir"]
        / "nor_programmer"
        / "nor_programmer.bin"
    )
    done = nor_program.program_bank(link, cfg, programmer, (image, dest))
    if done != 1:
        raise RuntimeError(f"the NOR programmer failed (tohost {done:#x})")
    return False


def write_sdram_flash(
    link: JtagLink, cfg: dict[str, Any], mif_path: Path
) -> bool:
    """Write the instruction `.mif` into its window of the SDRAM.

    The core is held while the image is written and checked by the CRC
    of the board, then released, so it restarts from the boot memory by
    itself.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    cfg : dict of {str: Any}
        The merged project config; `memory.sdram_windows` gives the
        window of the instruction memory.
    mif_path : Path
        The `.mif` of the instruction memory, word 0 at
        `memory.instr_origin` (0 by default).

    Returns
    -------
    bool
        True: the core restarts by itself.

    Raises
    ------
    flash_load.FlashLoadError
        The bitstream cannot hold the core, or the CRC differs.
    sdram_windows.WindowError
        The config has no window of the instruction memory.
    """
    window = sdram_windows.window_named(
        sdram_windows.windows_from_config(cfg), "INSTR"
    )
    _load_window(link, cfg, window, mif_words(mif_path))
    return True


def _load_window(
    link: JtagLink,
    cfg: dict[str, Any],
    window: sdram_windows.Window,
    words: Sequence[int],
) -> None:
    """Write the words of a window of a chip with the core held.

    The words count from the address 0 of the SoC. With `flash_image`,
    only the header and the program of the bank are written.
    """
    data = b"".join(w.to_bytes(4, "little") for w in words)
    start = window.base
    payload = data[start - int(cfg["memory"].get("instr_origin") or 0) :]
    header_size = 0
    if cfg.get("flash_image"):
        header = flash_image.verify(payload)
        header_size = flash_image.HEADER_SIZE
        payload = payload[: header_size + header.size]
    flash_load.load_flash(
        link, window, flash_load.FlashImage(start, payload, header_size)
    )


def _write_sram_code(
    link: JtagLink, cfg: dict[str, Any], mif_path: Path
) -> Path | None:
    """Write the part of a program that lives in the SRAM.

    The SRAM is written through its debug port, which holds the core and
    checks the CRC of the board.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to write to.
    cfg : dict of {str: Any}
        The merged project config; `memory.sram_code` gives where the
        instructions in the SRAM are.
    mif_path : Path
        The `.mif` of the instruction memory, word 0 at
        `memory.instr_origin` (0 by default).

    Returns
    -------
    Path or None
        None when the SRAM is the first instruction memory, which holds
        the whole program, so the core restarted by itself; otherwise a
        copy of the `.mif` with the words of the SRAM in zero, for the
        method that writes the first memory.

    Raises
    ------
    ValueError
        The program goes past an SRAM that is the first memory.
    """
    memory = cfg["memory"]
    code = memory["sram_code"]
    window = sdram_windows.Window(
        "INSTR", int(code["base"]), int(code["size"]), int(code["offset"])
    )
    words = mif_words(mif_path)
    # Daqui em diante as palavras contam do endereço 0 do SoC.
    lead = int(memory.get("instr_origin") or 0) // 4
    words = [0] * lead + words
    low, high = window.base // 4, window.end // 4
    alone = window.base == int(memory.get("instr_base", window.base))
    if alone and any(words[high:]):
        raise ValueError("the program goes past the instructions in the SRAM")
    if len(words[low:high]):
        _load_window(
            replace(link, sdram_instance=int(code["instance"])),
            # O cabeçalho de banco só existe na primeira memória.
            cfg | {"memory": memory | {"instr_origin": 0}}
            if alone
            else {"memory": {}},
            window,
            words[:high],
        )
    if alone:
        return None
    rest = words[:low] + [0] * len(words[low:high]) + words[high:]
    copy = mif_path.with_name(f"{mif_path.stem}.nosram.mif")
    lines = [f"    {i:04X} : {w:08X};" for i, w in enumerate(rest[lead:])]
    copy.write_text(mif_text(len(rest) - lead, lines), "utf-8")
    return copy
