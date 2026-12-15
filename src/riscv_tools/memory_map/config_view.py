"""The `memory` section of a project config, read from the platform map.

A project config names the platform file with `memory_map: <path>`. The
platform's `config` section says which regions are the instruction
memory and the data memory and which simulation memories take their
address width from the map:

```yaml
config:
  rom: instruction memory
  ram: data memory
  addr_widths: [boot_memory, rom, ram]
```

The base ISA of the platform's `profile` (`i` or `e`) becomes
`isa.base`, which picks `-march` and `-mabi` of the programs and of the
boot memory. A platform with an `address_bits` other than 32 also gives
`memory.addr_bits`, and one with an `rv64` profile gives `isa.xlen`. A
platform whose SDRAM regions do not start at byte 0 of the chip also
gives `memory.sdram_windows`. An instruction memory whose storage does
not start at the address 0 (see `flash_storage`) gives
`memory.instr_origin` and the generic `INSTR_STORAGE_ORIGIN_KIB`. also
gives `memory.sdram_windows`, and one whose data memory is kept in logic
(`storage: lut`) gives `memory.data_storage`.

The values come out as the `memory` keys the tools read
(`boot_memory_base`, `boot_memory_words`, `instr_base`, `instr_words`,
`data_base`, `data_words`, `tohost_addr` and `fromhost_addr`), as the
`TOHOST_ADDR` and `STDOUT_ADDR` environment of the simulation and as the
`sim.parameters.*_addr_width`, so no address or size is typed twice.
With a `memory` section (see `memory`) the parameters also carry the
choice of memories and caches, and `addr_widths` may be left out: it
then lists the boot memory and each internal memory.
"""

from pathlib import Path
from typing import Any, cast

from riscv_tools.memory_map import chip_split, host_map
from riscv_tools.memory_map import memory as memory_choice
from riscv_tools.memory_map.banks import bank_list
from riscv_tools.memory_map.config_pkg import render_variant
from riscv_tools.memory_map.core import (
    DEFAULT_ADDRESS_BITS,
    address_bits,
    load_platform,
    platform_dict,
    platform_list,
    symbols,
)
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.flash_storage import flash_storage
from riscv_tools.memory_map.irq_lines import listed_lines
from riscv_tools.memory_map.parts import data_parts, parts
from riscv_tools.memory_map.profile import resolve
from riscv_tools.memory_map.storage import DATA, LUT, lut_memories

DEFAULT_XLEN = 32


def _width(words: int) -> str:
    """Count the address bits of a memory of `words` words.

    Parameters
    ----------
    words : int
        The depth of the memory.

    Returns
    -------
    str
        The bits of the word address, as the generic string.
    """
    return str(max(words - 1, 0).bit_length())


def _instr_origin(platform: dict[str, Any], base: int, size: int) -> int:
    """Dá o endereço da primeira palavra guardada das instruções.

    Com várias memórias de instrução é o da primeira, a única gravada em
    execução.
    """
    several = parts(platform)
    if several:
        return several[0].storage_origin
    return flash_storage(base, size).origin


def _memory(platform: dict[str, Any], table: dict[str, int]) -> dict[str, int]:
    """Read the `memory` keys of the config off the map.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform: the `config` section names the instruction
        memory and data memory.
    table : dict of {str: int}
        The symbols of the map.

    Returns
    -------
    dict of {str: int}
        The bases and the words of the memories, and `tohost_addr`,
        `fromhost_addr` and `launch_addr` when the map reserves them.
    """
    spec = platform_dict(platform, "config")
    boot = platform_list(platform, "regions")[0]["name"]
    rom, ram = spec["instr"], spec["data"]
    memory = {
        "boot_memory_base": table[f"{boot}.base"],
        "boot_memory_words": table[f"{boot}.words"],
        "instr_base": table[f"{rom}.base"],
        "instr_words": table[f"{rom}.words"],
        "data_base": table[f"{ram}.base"],
        "data_words": table[f"{ram}.words"],
    }
    origin = _instr_origin(
        platform, table[f"{rom}.base"], table[f"{rom}.size"]
    )
    if origin:
        memory["instr_origin"] = origin
    for key in ("tohost", "fromhost", "launch"):
        if f"{key}.base" in table:
            memory[f"{key}_addr"] = table[f"{key}.base"]
    return memory


def _parameters(
    platform: dict[str, Any], memory: dict[str, int]
) -> dict[str, str | bool]:
    """Read the generics of the simulation top off the map.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform: `config.addr_widths` lists the memories.
    memory : dict of {str: int}
        The `memory` keys (see `_memory`).

    Returns
    -------
    dict of {str: str or bool}
        The address widths and the generics of the memories and caches
        (see `memory.parameters`), and the PLIC line of each source
        the platform lists (see `irq_lines`), which the runner passes
        only to a top that declares it. The base and the extensions
        are not generics of the top: they reach the core through the
        `config_pkg`. Empty for an ASIC platform, whose top takes
        every size from the package of the map.
    """
    if platform.get("target") == "asic":
        return {}
    words = {
        "boot_memory": memory["boot_memory_words"],
        "instr": memory["instr_words"],
        "data": memory["data_words"],
    }
    parameters: dict[str, str | bool] = {
        f"{name}_addr_width": _width(words[name])
        for name in memory_choice.addr_width_names(platform)
    }
    parameters |= memory_choice.parameters(platform)
    parameters |= {
        name: str(line) for name, line in listed_lines(platform).items()
    }
    if "instr_origin" in memory:
        kib = memory["instr_origin"] // 1024
        parameters["INSTR_STORAGE_ORIGIN_KIB"] = str(kib)
    return parameters


def _config_pkg(platform: dict[str, Any], platform_file: Path) -> str:
    """Render the `config_pkg` of the profile for the simulation.

    The base and the extensions of the core are constants of the
    `config_pkg`, not generics of the top, so the simulation of a
    profile other than the platform's own (`--profile`) compiles this
    text in place of the file of the platform.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    platform_file : Path
        The platform YAML, named in the header of the package.

    Returns
    -------
    str
        The package, or an empty string when the platform asks for no
        `generate.config_pkg`.
    """
    if "config_pkg" not in platform_dict(platform, "generate"):
        return ""
    return render_variant(platform, platform_file, platform_file.parent)


def _sdram_windows(
    platform: dict[str, Any],
) -> dict[str, dict[str, int]]:
    """Give the `memory.sdram_windows` of a split SDRAM chip.

    Without the key the host takes the data memory from the first byte
    of the chip, so the table is written only when a region starts
    elsewhere.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    dict of {str: dict of {str: int}}
        `base`, `size` and `offset` of each region that writes an
        `offset`; empty when all of them are at byte 0 of the chip.
    """
    found = chip_split.windows(platform)
    if not any(window.offset for window in found.values()):
        return {}
    return {
        name: {
            "base": window.base,
            "size": window.size,
            "offset": window.offset,
        }
        for name, window in found.items()
    }


def config_from_platform(platform_file: Path) -> dict[str, Any]:
    """Build the config keys that the platform map fixes.

    Parameters
    ----------
    platform_file : Path
        The platform YAML.

    Returns
    -------
    dict of {str: Any}
        A partial config with `isa`, `memory` (with `sdram_windows`
        when the platform splits the SDRAM chip) and `sim` (the `env`
        of the host words and the `parameters` of the simulation top).
    """
    platform = load_platform(platform_file)
    table = symbols(platform)
    memory = _memory(platform, table)
    base, _, xlen = resolve(platform, platform_file)
    env = {
        key: f"0x{table[symbol]:08X}"
        for key, symbol in (
            ("TOHOST_ADDR", "tohost.base"),
            ("STDOUT_ADDR", "stdout.base"),
        )
        if symbol in table
    }
    sim: dict[str, Any] = {"parameters": _parameters(platform, memory)}
    if env:
        sim["env"] = env
    config_pkg = _config_pkg(platform, platform_file)
    if config_pkg:
        sim["config_pkg"] = config_pkg
    windows = _sdram_windows(platform)
    config: dict[str, Any] = {
        "memory": {**memory, "sdram_windows": windows} if windows else memory,
        "isa": {"base": base},
        "sim": sim,
    }
    # Só uma plataforma fora do padrão (32 bits de endereço, RV32) leva
    # as chaves novas, de modo que as demais geram o mesmo arquivo.
    bits = address_bits(platform)
    if bits != DEFAULT_ADDRESS_BITS:
        config["memory"]["addr_bits"] = bits
    if xlen != DEFAULT_XLEN:
        config["isa"]["xlen"] = xlen
    # A RAM em lógica não é uma memória que a JTAG alcança.
    in_logic = any(item.use == DATA for item in lut_memories(platform))
    # Entre várias, `data_segments` diz quais a JTAG não alcança.
    if in_logic and not data_parts(platform):
        config["memory"]["data_storage"] = LUT
    several = parts(platform)
    if several:
        # Só a primeira memória de instruções é gravada em execução.
        config["memory"]["instr_first_end"] = several[0].end
        # Cada emulada tem o seu arquivo de conteúdo no bitstream.
        config["memory"]["instr_emulated"] = [
            {"index": p.index, "base": p.base, "size": p.end - p.base}
            for p in several
            if p.device is None
        ]
    config["memory"] |= host_map.memory_keys(platform)
    banks = bank_list(platform)
    if banks:
        config["instr_banks"] = {
            "banks": [
                {
                    "name": str(bank["name"]),
                    "base": evaluate(bank["base"]),
                    "size": evaluate(bank["size"]),
                }
                for bank in banks
            ]
        }
    return config


def _bank_specs(generate: dict[str, Any], bank: str) -> str | None:
    """Find the specs file of one bank in `generate.bank_specs`.

    Parameters
    ----------
    generate : dict of {str: Any}
        The `generate` section of the platform.
    bank : str
        The bank the test programs are linked for (`A` or `B`).

    Returns
    -------
    str or None
        The path of the entry whose `rom` is `BANK_<bank>_PAYLOAD`, or
        None when the platform has no such entry.
    """
    wanted = f"BANK_{bank.upper()}_PAYLOAD"
    entries = cast("list[dict[str, Any]]", generate.get("bank_specs") or [])
    for entry in entries:
        if str(entry.get("instr", "")) == wanted:
            return str(entry["path"])
    return None


def paths_from_platform(
    platform_file: Path, bank: str | None
) -> dict[str, Any]:
    """Give the config paths that the platform already names.

    The `generate` section writes the specs file of the linker and the
    linker script of the boot memory, so the config does not need to
    repeat their paths. What the config writes itself still wins, since
    these keys are only defaults.

    Parameters
    ----------
    platform_file : Path
        The platform YAML.
    bank : str or None
        The bank of `flash_image.bank` when the programs are packed as
        an instruction memory image; their specs file is the one of that
        bank.

    Returns
    -------
    dict of {str: Any}
        A partial config with `toolchain.specs` and
        `paths.boot_memory_linker_script`, leaving out what the
        platform does not generate.
    """
    generate = platform_dict(load_platform(platform_file), "generate")
    plain = cast("dict[str, Any]", generate.get("specs") or {})
    boot_ld = cast("dict[str, Any]", generate.get("boot_ld") or {})
    specs = _bank_specs(generate, bank) if bank else plain.get("path")
    linker = boot_ld.get("path")
    found: dict[str, Any] = {}
    if specs:
        found["toolchain"] = {"specs": str(specs)}
    if linker:
        found["paths"] = {"boot_memory_linker_script": str(linker)}
    return found
