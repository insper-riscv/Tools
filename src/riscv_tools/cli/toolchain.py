"""Read the toolchain and build settings from the project config."""

from pathlib import Path
from typing import Any, cast

from riscv_tools.compiler import BuildSetup, LinkSetup
from riscv_tools.libs_build import (
    BUILDER,
    DEFAULT_CACHE,
    generator_available,
    pthread_include,
)
from riscv_tools.spike_exec import SpikeTarget


def _rom_regions(mem: dict[str, Any]) -> list[tuple[int, int]]:
    """Cover the instruction storage and where it is linked at.

    Parameters
    ----------
    mem : dict of {str: Any}
        The `memory` keys of the config.

    Returns
    -------
    list of (int, int)
        One region when the two touch, else the storage that starts at
        `instr_origin` and then the instruction memory at `instr_base`.
    """
    origin = int(mem.get("instr_origin") or 0)
    size = int(mem["instr_words"]) * 4
    base = int(mem.get("instr_base", origin))
    if base < origin or base > origin + size:
        return [(origin, size), (base, size)]
    return [(origin, base - origin + size)]


def _spike_mem_regions(cfg: dict[str, Any]) -> list[tuple[int, int]]:
    """Build the mem_regions of generate_golden from a config.

    The config is the one of the project.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config: uses memory.instr_words/data_base/
        data_words and, optionally, memory.instr_origin and instr_base.

    Returns
    -------
    list of (int, int)
        The regions of the instruction memory and then the one of the
        data memory, byte-sized. Spike needs the instruction memory both
        from `instr_origin`, where a bare-metal ELF may be linked, and
        at `instr_base`, where the map puts it.
    """
    mem = cfg["memory"]
    return [*_rom_regions(mem), (mem["data_base"], mem["data_words"] * 4)]


def spike_target(
    cfg: dict[str, Any], isa: str, entry_symbol: str = "_start"
) -> SpikeTarget:
    """Build the Spike run settings of a project.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config.
    isa : str
        The `--isa=` value, which should match the test's own march.
    entry_symbol : str, optional
        The symbol execution starts at. Defaults to `_start`.

    Returns
    -------
    SpikeTarget
        The binaries, ISA, memory regions and symbols of the run.
    """
    return SpikeTarget(
        spike_bin=cfg["emulator"]["spike_bin"],
        nm_bin=cfg["toolchain"]["nm"],
        isa=isa,
        mem_regions=_spike_mem_regions(cfg),
        tohost_symbol=cfg["emulator"]["tohost_symbol"],
        entry_symbol=entry_symbol,
        objcopy_bin=cfg["toolchain"]["objcopy"],
    )


def _toolchain_cfg(cfg: dict[str, Any], root: Path) -> dict[str, Any]:
    """Return the `toolchain:` section with `specs` resolved.

    The specs and the library cache are resolved against the project
    root; without `libs_cache`, the cache of `build-libs` is used when
    the machine has the generator of the image and its sources.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config.
    root : Path
        The consuming project's root directory.

    Returns
    -------
    dict of {str: Any}
        A copy of `cfg["toolchain"]` whose `specs` (when set) is an
        absolute path, so gcc finds it from any working directory.
    """
    toolchain = dict(cfg["toolchain"])
    if toolchain.get("specs"):
        toolchain["specs"] = str((root / toolchain["specs"]).resolve())
    cache = toolchain.get("libs_cache")
    if cache is None:
        builder = str(toolchain.get("libs_build") or BUILDER)
        gcc = str(toolchain.get("gcc") or "riscv32-unknown-elf-gcc")
        found = generator_available(builder, gcc)
        cache = str(DEFAULT_CACHE) if found else None
    toolchain["libs_cache"] = str((root / cache).resolve()) if cache else None
    folders = [root / cfg["paths"]["include_dir"], *include_dirs(cfg, root)]
    found = pthread_include(toolchain, folders)
    toolchain["pthread_include"] = None if found is None else str(found)
    return toolchain


def optional_path(cfg: dict[str, Any], root: Path, key: str) -> Path | None:
    """Resolve an optional `paths.<key>` against the project root.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config.
    root : Path
        The consuming project's root directory.
    key : str
        The key under `paths:` (e.g. "crt0", "linker_script").

    Returns
    -------
    Path or None
        `root / paths.<key>`, or None when the key is not set.
    """
    value = cfg.get("paths", {}).get(key)
    return root / value if value else None


def syscalls_sources(cfg: dict[str, Any], root: Path) -> list[Path]:
    """Resolve the platform sources every test is compiled with.

    These are `paths.sources` (the platform's own parts of the runtime,
    for instance `_exit`) and the optional `paths.syscalls`, a
    self-contained implementation (for example of malloc()) for projects
    that link with libc "none" (-nostdlib). A project that needs neither
    omits them, and this returns an empty list.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config.
    root : Path
        The consuming project's root directory.

    Returns
    -------
    list of Path
        The `paths.sources` entries, then `paths.syscalls` if set, each
        under the project root, meant to be spliced into a compile_test
        call's extra_sources.
    """
    paths = cfg.get("paths", {})
    syscalls = paths.get("syscalls")
    return [
        *[root / source for source in paths.get("sources", [])],
        *([root / syscalls] if syscalls else []),
    ]


def include_dirs(cfg: dict[str, Any], root: Path) -> list[Path]:
    """Resolve `paths.include_dirs` against the project root.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config.
    root : Path
        The consuming project's root directory.

    Returns
    -------
    list of Path
        The folders under the project root, in the order written (empty
        when the key is absent).

    Raises
    ------
    ValueError
        `paths.include_dirs` is not a list of strings.
    """
    listed = cast("object", cfg.get("paths", {}).get("include_dirs") or [])
    if not isinstance(listed, list) or not all(
        isinstance(item, str) for item in cast("list[object]", listed)
    ):
        raise ValueError("paths.include_dirs must be a list of strings")
    return [root / item for item in cast("list[str]", listed)]


def build_setup(cfg: dict[str, Any], root: Path) -> BuildSetup:
    """Build the compile settings shared by every test of a project.

    Parameters
    ----------
    cfg : dict of {str: Any}
        The merged project config.
    root : Path
        The consuming project's root directory.

    Returns
    -------
    BuildSetup
        The toolchain, ISA, include directory, crt0, linker script and
        platform sources of the project.
    """
    return BuildSetup(
        toolchain_cfg=_toolchain_cfg(cfg, root),
        isa_cfg=cfg["isa"],
        default_timeout_seconds=cfg["quartus"]["default_timeout_seconds"],
        include_dir=root / cfg["paths"]["include_dir"],
        include_dirs=include_dirs(cfg, root),
        link=LinkSetup(
            crt0=optional_path(cfg, root, "crt0"),
            linker=optional_path(cfg, root, "linker_script"),
            extra_sources=syscalls_sources(cfg, root),
        ),
    )
