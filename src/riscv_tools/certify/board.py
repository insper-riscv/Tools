"""Run the ACT4 ELFs on the board, from the SDRAM.

Each ELF is one flat image that starts at the base of the SDRAM. The
host loads it through the SDRAM debug port while the core is parked in
the boot memory, then lets the core go:

1. For each ELF, the host zeroes the SDRAM region, writes the image,
   restarts the core by writing fromhost and reads the HTIF `tohost`
   word until it is odd (1 is a PASS) or the time runs out.
2. Once, with the first ELF already in the SDRAM, the instruction
   memory gets a three-instruction stub (`fence.i`, `lui t0, base`,
   `jr t0`) that sends the core to it. A loader that releases the core
   by itself takes the place of that first pulse of fromhost.
3. With `act.board_display` set, the display shows `AC` and the ELF
   number (`AC0001`), and the first red LED stays lit after a failure.

The board must be programmed with the SDRAM platform and the core
parked.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TypedDict, Unpack

from riscv_tools import (
    bin_to_image,
    display,
    htif,
    rom_writer,
    sdram_debug,
)
from riscv_tools.certify import core as certify_core
from riscv_tools.certify.flash import (
    ElfDoesNotFitError,
    bank_image,
    image_words,
    write_flash_stub,
)
from riscv_tools.certify.segments import load_segments, region_image
from riscv_tools.certify.symbols import elf_symbol
from riscv_tools.jtag import JtagLink

_DEFAULT_REGION_BYTES = 0x100000


_DEFAULT_TIMEOUT_S = 30


# What run_elf's result means: True is a PASS, False a FAIL and None a
# timeout.
VERDICTS = {True: "PASS", False: "FAIL", None: "TIMEOUT"}


class CodeTooLargeError(ElfDoesNotFitError):
    """The code of an ELF does not fit in the instruction storage."""


@dataclass(frozen=True)
class SdramRegion:
    """Where and for how long an ELF runs in the SDRAM."""

    base: int
    words: int
    timeout_s: float


def run_elf(
    link: JtagLink,
    cfg: dict[str, Any],
    elf: Path,
    region: SdramRegion,
    start: Callable[[], None] | None = None,
) -> tuple[bool | None, int, float]:
    """Load one ELF into the SDRAM, run it and read its `tohost`.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to use.
    cfg : dict of {str: Any}
        The merged project config: memory.data_base/fromhost_addr and
        the data memory backend.
    elf : Path
        The ACT4 ELF.
    region : SdramRegion
        The first address of the SDRAM, the words of it that the ELF
        may use (zeroed before the load) and how long to wait for
        `tohost`.
    start : callable, optional
        Releases the core on the loaded image; the pulse of fromhost
        when omitted.

    Returns
    -------
    tuple of (bool or None, int, float)
        True for a PASS, False for a FAIL, None for a timeout; the
        number of words loaded; the seconds from the restart to the end.

    Raises
    ------
    ElfDoesNotFitError
        The ELF or `tohost` is outside the SDRAM region; the board is
        not touched.
    """
    tohost_word = (elf_symbol(elf, "tohost") - region.base) // 4
    words = image_words(elf, region.base, region.words)
    sdram_debug.fill(link, 0, region.words, 0)
    sdram_debug.load_words(link, 0, words)

    if start is None:
        htif.pulse_fromhost_configured(link, cfg)
    else:
        start()
    started = time.monotonic()
    while time.monotonic() - started < region.timeout_s:
        (tohost,) = sdram_debug.read_words(link, tohost_word, 1)
        if tohost & 1:
            return tohost == 1, len(words), time.monotonic() - started
    return None, len(words), time.monotonic() - started


def flash_code(cfg: dict[str, Any], elf: Path, sdram_base: int) -> bytes:
    """Build the image of one ELF for the instruction memory storage.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config: act.flash_base and, for a platform
        whose boot memory runs only a bank with a valid header,
        act.flash_bank and act.flash_entry (the address the code of
        the ELF is linked at, after the header page and the payload of
        the bank).
    elf : Path
        The ACT4 ELF.
    sdram_base : int
        First address of the SDRAM, where the code ends.

    Returns
    -------
    bytes
        The code from `flash_base`, or the bank (header, payload that
        jumps to the code, then the code) when a bank is named, placed
        from `memory.instr_origin`, the address of word 0 of the
        storage.
    """
    segments = load_segments(elf)
    if cfg["act"].get("flash_bank") is None:
        base = int(str(cfg["act"]["flash_base"]), 0)
        return region_image(segments, base, sdram_base)
    entry = int(str(cfg["act"]["flash_entry"]), 0)
    code = region_image(segments, entry, sdram_base)
    image, base = bank_image(cfg, code, entry, cfg["act"]["flash_bank"])
    # the storage is addressed raw: its word 0 is memory.instr_origin
    origin = int(cfg.get("memory", {}).get("instr_origin") or 0)
    return bytes(base - origin) + image


@dataclass(frozen=True)
class BoardRun:
    """What every ELF of a run on the board shares.

    `root` is the project root, where the instruction writer finds its
    programmer. `start` releases the core on an ELF loaded into the
    SDRAM; None keeps the pulse of fromhost.
    """

    build_dir: Path
    show_display: bool
    root: Path | None = None
    start: Callable[[], None] | None = None


def run_elf_flash(
    link: JtagLink,
    cfg: dict[str, Any],
    elf: Path,
    region: SdramRegion,
    run: BoardRun,
) -> tuple[bool | None, int, float]:
    """Load one ELF into both memories, run it, read `tohost`.

    The code and the constants of the ELF go to the storage of the FLASH
    chip over the memory editor, the data to the SDRAM through the debug
    port. The boot memory jumps to the instruction memory after the
    restart, with a `fence.i` that drops the lines of the previous ELF.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to use.
    cfg : dict of {str: Any}
        The merged project config: memory.data_base/fromhost_addr,
        quartus.instr_mem_instances, act.flash_base and act.flash_words
        (the words of the instruction memory storage in the FPGA).
    elf : Path
        The ACT4 ELF of the target with the instruction memory behind
        the caches.
    region : SdramRegion
        The first address of the SDRAM, the words of it that the ELF
        may use (zeroed before the load) and how long to wait for
        `tohost`.
    run : BoardRun
        Where the instruction memory image goes and the project root.

    Returns
    -------
    tuple of (bool or None, int, float)
        True for a PASS, False for a FAIL, None for a timeout; the
        number of words of code in the instruction memory; the seconds
        from the restart to the end.

    Raises
    ------
    CodeTooLargeError
        The code of the ELF does not fit in the instruction memory
        storage; the board is not touched.
    ElfDoesNotFitError
        The data or `tohost` of the ELF is outside the SDRAM region; the
        board is not touched.
    """
    flash_words = int(cfg["act"]["flash_words"])
    image = flash_code(cfg, elf, region.base)
    if len(image) > flash_words * 4:
        raise CodeTooLargeError(
            f"the code takes {len(image)} bytes, "
            f"the instruction memory storage {flash_words * 4}"
        )
    words = image_words(elf, region.base, region.words)
    bin_path = run.build_dir / "flash_image.bin"
    mif_path = run.build_dir / "flash_image.mif"
    bin_path.write_bytes(image or bytes(4))
    bin_to_image.bin_to_mif(bin_path, mif_path, depth=flash_words)

    tohost_word = (elf_symbol(elf, "tohost") - region.base) // 4
    sdram_debug.fill(link, 0, region.words, 0)
    sdram_debug.load_words(link, 0, words)
    # the JTAG loader restarts the core by itself; the memory editor
    # needs the pulse of fromhost
    restarted = rom_writer.write_rom_configured(link, cfg, mif_path, run.root)

    if not restarted:
        htif.pulse_fromhost_configured(link, cfg)
    started = time.monotonic()
    while time.monotonic() - started < region.timeout_s:
        (tohost,) = sdram_debug.read_words(link, tohost_word, 1)
        if tohost & 1:
            return tohost == 1, len(image) // 4, time.monotonic() - started
    return None, len(image) // 4, time.monotonic() - started


class BoardOptions(TypedDict, total=False):
    """The optional settings of `run_suite_on_board`."""

    build: bool


def find_elfs(
    act_cfg: dict[str, Any],
    root: Path,
    only: list[str] | None,
    *,
    build: bool,
) -> list[Path]:
    """List the ACT4 ELFs to run, building them first when asked.

    Parameters
    ----------
    act_cfg : dict of {str: Any}
        The `act` section of the config.
    root : Path
        The consuming project's root directory.
    only : list of str or None
        Names of the ELFs to keep; all when empty or None.
    build : bool
        Build with ACT4's own `make` first.

    Returns
    -------
    list of Path
        The ELFs to run.
    """
    return [
        e
        for e in certify_core.suite_elfs({"act": act_cfg}, root, build=build)
        if not only or e.stem in only
    ]


def run_suite_on_board(
    cfg: dict[str, Any],
    root: Path,
    build_dir: Path,
    link: JtagLink,
    only: list[str] | None = None,
    **options: Unpack[BoardOptions],
) -> dict[str, bool | None]:
    """Build the SDRAM target ACT4 ELFs and run each one on the board.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config:
        act.vendor_dir/target_config/extensions/jobs/
        sdram_base/sdram_region_bytes/board_timeout_s, memory and
        quartus.
    root : Path
        The consuming project's root directory.
    build_dir : Path
        Where scratch files go.
    link : JtagLink
        Which JTAG cable/chip to use.
    only : list of str, optional
        Names of the ELFs to run (without the extension); all when
        omitted.
    **options : Unpack[BoardOptions]
        The keyword settings, described below.
    build : bool, optional
        Build the ELFs with ACT4's own `make` first. With False the ELFs
        that an earlier build left under the ACT4 work directory are
        used: the build needs the Ruby and Sail toolchain, which a
        machine with the board may not have.

    Returns
    -------
    dict of {str: bool or None}
        The result of each ELF run: True PASS, False FAIL, None timeout.
    """
    act_cfg = cfg["act"]
    region = _sdram_region(act_cfg)
    elfs = find_elfs(act_cfg, root, only, build=options.get("build", True))
    build_dir.mkdir(parents=True, exist_ok=True)
    run = BoardRun(build_dir, bool(act_cfg.get("board_display", False)), root)
    if act_cfg.get("flash_base") is None:
        start = _stub_starter(link, cfg, run, region.base)
        run = replace(run, start=start)
    return _run_elfs(
        link,
        cfg,
        elfs,
        region,
        run,
    )


def _stub_starter(
    link: JtagLink, cfg: dict[str, Any], run: BoardRun, sdram_base: int
) -> Callable[[], None]:
    """Build the release of the core for ELFs that run from the SDRAM.

    The stub in the instruction memory is written on the first call,
    with the first ELF already in the SDRAM, because the loader of the
    instruction memory releases the core by itself. Every other release
    is the pulse of fromhost.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to use.
    cfg : dict of {str: Any}
        The merged project config.
    run : BoardRun
        Where the image of the stub goes and the project root.
    sdram_base : int
        First address of the SDRAM.

    Returns
    -------
    callable
        The release, to call after each load.
    """
    written = False

    def start() -> None:
        nonlocal written
        if not written:
            written = True
            if write_flash_stub(
                link, cfg, run.build_dir, sdram_base, run.root
            ):
                return
        htif.pulse_fromhost_configured(link, cfg)

    return start


def _sdram_region(act_cfg: dict[str, Any]) -> SdramRegion:
    """Read the SDRAM region and the timeout from the `act:` config.

    Parameters
    ----------
    act_cfg : dict of {str: Any}
        The `act:` section of the config.

    Returns
    -------
    SdramRegion
        The base, the size in words and the per-ELF timeout.
    """
    return SdramRegion(
        base=int(str(act_cfg["sdram_base"]), 0),
        words=int(
            str(act_cfg.get("sdram_region_bytes", _DEFAULT_REGION_BYTES)), 0
        )
        // 4,
        timeout_s=float(act_cfg.get("board_timeout_s", _DEFAULT_TIMEOUT_S)),
    )


def _run_elfs(
    link: JtagLink,
    cfg: dict[str, Any],
    elfs: list[Path],
    region: SdramRegion,
    run: BoardRun,
) -> dict[str, bool | None]:
    """Run each ELF on the board, showing its number on the display.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to use.
    cfg : dict of {str: Any}
        The merged project config.
    elfs : list of Path
        The ELFs to run, in order.
    region : SdramRegion
        Where the ELFs are loaded and how long each may run.
    run : BoardRun
        The directory of the scratch files and whether to write the ELF
        number and the failure flag to the board's display.

    Returns
    -------
    dict of {str: bool or None}
        The result of each ELF run: True PASS, False FAIL, None timeout.
    """
    show_display = run.show_display
    if show_display:
        # a new session starts without a failure
        display.write_fail(link, False)
    results: dict[str, bool | None] = {}
    for index, elf in enumerate(elfs):
        if show_display:
            display.write_display(link, display.encode_act(index + 1))
        passed, detail = _run_one(link, cfg, elf, region, run)
        results[elf.stem] = passed
        if show_display and passed is not True:
            # the first red LED stays lit once any ELF has failed or
            # timed out
            display.write_fail(link, True)
        print(f"{elf.stem}: {VERDICTS[passed]} ({detail})")
    return results


def _run_one(
    link: JtagLink,
    cfg: dict[str, Any],
    elf: Path,
    region: SdramRegion,
    run: BoardRun,
) -> tuple[bool | None, str]:
    """Run one ELF of the suite and describe the run.

    Parameters
    ----------
    link : JtagLink
        Which JTAG cable/chip to use.
    cfg : dict of {str: Any}
        The merged project config.
    elf : Path
        The ACT4 ELF.
    region : SdramRegion
        Where the ELF is loaded and how long it may run.
    run : BoardRun
        Where the instruction memory image goes and how the core starts.

    Returns
    -------
    tuple of (bool or None, str)
        The verdict (False for an ELF that does not fit, which is not
        run) and the text shown beside it.
    """
    try:
        if cfg["act"].get("flash_base") is not None:
            passed, words, seconds = run_elf_flash(link, cfg, elf, region, run)
        else:
            passed, words, seconds = run_elf(link, cfg, elf, region, run.start)
    except ElfDoesNotFitError as error:
        return False, f"not run: {error}"
    return passed, f"{words * 4} bytes, {seconds:.1f}s"
