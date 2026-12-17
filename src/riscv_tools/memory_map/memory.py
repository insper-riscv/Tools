"""The `memory` section of a platform: memories and caches.

The platform picks four independent choices: whether the instruction
memory (the instruction memory) and the data memory are outside the
chip, and whether an instruction cache (`icache`, the $I) and a data
cache (`dcache`, the $D) exist. Nine of the sixteen combinations are
valid: the instruction cache needs the instruction memory on the bus and
the data cache needs the data memory on the bus.

```yaml
memory:
  rom:    {external: true}
  ram:    {external: true}
  icache: {enabled: true, size_bits: 4096}
  dcache: {enabled: true, size_bits: 4096}
```

Nothing has a default: a missing field is an error, so a platform never
builds a combination other than the one its author wrote. `size_bits`
is only needed when the cache is enabled.

`--memory` of the command line replaces fields of the section for one
run, so a matrix of tests runs the same platform over the sixteen
combinations. Its syntax is a comma list of `key=value`:

| Key | Values |
| :--- | :--- |
| `rom`, `ram` | `int` or `ext` |
| `icache`, `dcache` | `on`, `off` or a size in bits (turns it on) |

A key that is not named keeps the platform's choice. A platform
without a `memory` section needs the four keys. `on` without a size
takes the `size_bits` of the platform, or 4096 when it has none.
"""

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.memory_map.core import (
    Mismatch,
    address_bits,
    peripheral_list,
    platform_dict,
    platform_list,
)
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.layout import DATA, INSTR

MIN_CACHE_BITS = 256
DEFAULT_CACHE_BITS = 4096
MIN_WINDOW_BITS = 26
MAX_WINDOW_BITS = 29
# The instruction memory devices the core cannot erase or program.
WINDOWLESS_ROM_DEVICES = ("sdram", "sram")
PAGE = 4096
MAX_WRITE_BUFFER = 16

_FIELDS = {
    "instr": ("external", "backend", "device", "latency", "sector_bytes"),
    "data": ("external", "backend", "device", "latency", "fetch"),
    "icache": ("enabled", "size_bits"),
    "dcache": (
        "enabled",
        "size_bits",
        "write_buffer",
        "scratch_kib",
        "scratch_base",
    ),
}
# Where each choice is written in the `memory` block of a platform.
_WRITTEN = {
    "instr": "instructions",
    "data": "data",
    "icache": "instructions.cache",
    "dcache": "data.cache",
}
_LOCATIONS = {
    "int": False,
    "internal": False,
    "ext": True,
    "external": True,
}
_SWITCHES = {"on": True, "off": False}

_override: list[dict[str, dict[str, Any]] | None] = [None]


@dataclass(frozen=True)
class Memory:
    """The memories and caches a platform chose.

    Parameters
    ----------
    instr_external : bool
        The instruction memory sits outside the chip.
    data_external : bool
        The data memory sits outside the chip.
    mem_l1i : bool
        The instruction cache exists.
    mem_l1d : bool
        The data cache exists.
    mem_l1i_size_bits : int
        The size of the instruction cache in bits (256 without one).
    mem_l1d_size_bits : int
        The size of the data cache in bits (256 without one).
    mem_l1d_write_buffer : int
        The words of the write buffer of the data cache (0 for none).
    """

    instr_external: bool
    data_external: bool
    mem_l1i: bool
    mem_l1d: bool
    mem_l1i_size_bits: int
    mem_l1d_size_bits: int
    mem_l1d_write_buffer: int = 0


def _entry(key: str, value: str) -> dict[str, Any]:
    """Turn one `key=value` of `--memory` into a section entry.

    Parameters
    ----------
    key : str
        `rom`, `ram`, `icache` or `dcache`.
    value : str
        What follows the `=`.

    Returns
    -------
    dict of {str: Any}
        The fields to merge into the entry of the section.

    Raises
    ------
    ValueError
        If the key or the value is not valid.
    """
    if key not in _FIELDS:
        raise ValueError(
            f"--memory: unknown key {key!r} (use instr, data, icache, dcache)"
        )
    if key in ("instr", "data") and value in _LOCATIONS:
        return {"external": _LOCATIONS[value]}
    if key in ("icache", "dcache") and value in _SWITCHES:
        return {"enabled": _SWITCHES[value]}
    if key in ("icache", "dcache") and value.isdecimal():
        return {"enabled": True, "size_bits": int(value)}
    want = "int or ext" if key in ("instr", "data") else "on, off or a size"
    raise ValueError(f"--memory: {key}={value!r} is not valid (use {want})")


def parse_override(text: str) -> dict[str, dict[str, Any]]:
    """Read the value of `--memory`.

    Parameters
    ----------
    text : str
        A comma list such as `instr=ext,data=int,icache=on,dcache=off`.

    Returns
    -------
    dict of {str: dict of {str: Any}}
        The entries of the section the text names.

    Raises
    ------
    ValueError
        If a pair is malformed, repeated, or has an unknown key or
        value.
    """
    out: dict[str, dict[str, Any]] = {}
    for pair in text.split(","):
        key, sign, value = pair.strip().partition("=")
        if not sign:
            raise ValueError(f"--memory: {pair!r} is not key=value")
        if key in out:
            raise ValueError(f"--memory: {key!r} is given twice")
        out[key] = _entry(key, value.strip().lower())
    return out


def set_override(text: str | None) -> None:
    """Replace fields of the `memory` of the platforms read from now on.

    Parameters
    ----------
    text : str or None
        The value of `--memory`, or None to follow each platform.

    Raises
    ------
    ValueError
        If the text is not valid (see `parse_override`).
    """
    _override[0] = None if text is None else parse_override(text)


def _merged(platform: dict[str, Any]) -> Any:
    """Lay the override over the `memory` section of the platform.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    Any
        The section as the platform wrote it when there is no
        override, None when neither exists, otherwise the merged
        mapping.
    """
    section = platform.get("memory")
    override = _override[0]
    if override is None or not isinstance(section or {}, dict):
        return section
    merged = deepcopy(cast(dict[str, Any], section or {}))
    for key, entry in override.items():
        old = merged.get(key)
        merged[key] = (old if isinstance(old, dict) else {}) | entry
        if key.endswith("cache") and merged[key].get("enabled"):
            merged[key].setdefault("size_bits", DEFAULT_CACHE_BITS)
    return merged


def declared(platform: dict[str, Any]) -> bool:
    """Say whether the platform (or the command line) has a `memory`.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    bool
        True when a `memory` section is to be read.
    """
    return _merged(platform) is not None


def _problem(detail: str) -> Mismatch:
    """Wrap a message as a problem of the memory choice.

    Parameters
    ----------
    detail : str
        What is wrong.

    Returns
    -------
    Mismatch
        The problem.
    """
    return Mismatch("memory", "", detail)


def _flag(
    raw: dict[str, Any], key: str, field: str, found: list[Mismatch]
) -> bool:
    """Read one boolean field of the section.

    Parameters
    ----------
    raw : dict of {str: Any}
        The merged section.
    key : str
        `rom`, `ram`, `icache` or `dcache`.
    field : str
        `external` or `enabled`.
    found : list of Mismatch
        Where a missing or malformed field is reported.

    Returns
    -------
    bool
        The value; False when it is not valid.
    """
    entry = raw.get(key)
    fields = cast(dict[str, Any], entry) if isinstance(entry, dict) else {}
    value = fields.get(field)
    if not isinstance(value, bool):
        written = f"memory.{_WRITTEN[key]}"
        found.append(
            _problem(f"{written}.on_bus is required (true or false)")
            if field == "external"
            else _problem(f"{written} is not declared (--memory {key}=...)")
        )
        return False
    return value


def _bits(
    raw: dict[str, Any], key: str, enabled: bool, found: list[Mismatch]
) -> int:
    """Read the size of a cache.

    Parameters
    ----------
    raw : dict of {str: Any}
        The merged section.
    key : str
        `icache` or `dcache`.
    enabled : bool
        Whether the cache exists.
    found : list of Mismatch
        Where a missing or invalid size is reported.

    Returns
    -------
    int
        `size_bits` of an enabled cache, the minimum otherwise.
    """
    entry = raw.get(key)
    fields = cast(dict[str, Any], entry) if isinstance(entry, dict) else {}
    value = fields.get("size_bits")
    if value is None:
        if enabled:
            found.append(
                _problem(
                    f"memory.{_WRITTEN[key]}.size_bits is required when "
                    "enabled"
                )
            )
        return MIN_CACHE_BITS
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < MIN_CACHE_BITS
        or value & (value - 1)
    ):
        found.append(
            _problem(
                f"memory.{_WRITTEN[key]}.size_bits ({value!r}) must be a "
                f"power of two of at least {MIN_CACHE_BITS}"
            )
        )
        return MIN_CACHE_BITS
    return value if enabled else MIN_CACHE_BITS


def _buffer(raw: dict[str, Any], found: list[Mismatch]) -> int:
    """Read the write buffer of the data cache.

    Parameters
    ----------
    raw : dict of {str: Any}
        The merged section.
    found : list of Mismatch
        Where an invalid depth is reported.

    Returns
    -------
    int
        `write_buffer` of the data cache, 0 when it is left out.
    """
    entry = raw.get("dcache")
    fields = cast(dict[str, Any], entry) if isinstance(entry, dict) else {}
    value = fields.get("write_buffer", 0)
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 0 <= value <= MAX_WRITE_BUFFER
    ):
        found.append(
            _problem(
                f"memory.data.cache.write_buffer ({value!r}) must be an "
                f"integer from 0 to {MAX_WRITE_BUFFER}"
            )
        )
        return 0
    return value


def _unknown(raw: dict[str, Any]) -> list[Mismatch]:
    """Find keys of the section that no combination uses.

    Parameters
    ----------
    raw : dict of {str: Any}
        The merged section.

    Returns
    -------
    list of Mismatch
        One per unknown key.
    """
    found = [
        _problem(f"memory.{key} is not a memory choice")
        for key in raw
        if key not in _FIELDS
    ]
    for key, fields in _FIELDS.items():
        entry = raw.get(key)
        if isinstance(entry, dict):
            found += [
                _problem(
                    f"memory.{_WRITTEN[key]}.{field} is not a field of "
                    f"memory.{_WRITTEN[key]}"
                )
                for field in cast(dict[str, Any], entry)
                if field not in fields and field != "storage"
            ]
    return found


def read(platform: dict[str, Any]) -> tuple[Memory | None, list[Mismatch]]:
    """Read the memory choice and check that it is well formed.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    tuple of (Memory or None, list of Mismatch)
        The choice (None when the platform and the command line leave
        it out) and the problems of its fields.
    """
    raw = _merged(platform)
    if raw is None:
        return None, []
    if not isinstance(raw, dict):
        return None, [_problem("memory must be a mapping")]
    section = cast(dict[str, Any], raw)
    found = _unknown(section)
    has_i = _flag(section, "icache", "enabled", found)
    has_d = _flag(section, "dcache", "enabled", found)
    memory = Memory(
        instr_external=_flag(section, "instr", "external", found),
        data_external=_flag(section, "data", "external", found),
        mem_l1i=has_i,
        mem_l1d=has_d,
        mem_l1i_size_bits=_bits(section, "icache", has_i, found),
        mem_l1d_size_bits=_bits(section, "dcache", has_d, found),
        mem_l1d_write_buffer=_buffer(section, found),
    )
    return memory, found


def resolve(platform: dict[str, Any]) -> Memory | None:
    """Read the memory choice, which must be well formed.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    Memory or None
        The choice; None when the platform leaves it out.

    Raises
    ------
    ValueError
        If a field is missing or invalid.
    """
    memory, found = read(platform)
    if found:
        raise ValueError("; ".join(str(p) for p in found))
    return memory


def region_span(
    platform: dict[str, Any], key: str
) -> tuple[str, int, int] | None:
    """Find the region the platform names as one of its memories.

    The default regions, `FLASH` and `RAM`, are the envelopes of the
    segments of `memory.instructions` and `memory.data` (see
    `riscv_tools.memory_map.segments`).

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform: `config` or `generate.vhdl` names the
        regions in `rom` and `ram`.
    key : str
        `rom` or `ram`.

    Returns
    -------
    tuple of (str, int, int) or None
        The name, base and size of the region; None when the platform
        does not name it.
    """
    vhdl = cast(
        dict[str, Any], platform_dict(platform, "generate").get("vhdl") or {}
    )
    default = {"instr": INSTR, "data": DATA}[key]
    name = (
        platform_dict(platform, "config").get(key) or vhdl.get(key) or default
    )
    for region in platform_list(platform, "regions"):
        if region["name"] == name:
            return (
                str(name),
                evaluate(region["base"]),
                evaluate(region["size"]),
            )
    return None


def _fits(regions: list[tuple[str, int, int]], bits: int) -> bool:
    """Say whether every region sits inside one aligned window.

    Parameters
    ----------
    regions : list of tuple of (str, int, int)
        The name, base and size of the regions.
    bits : int
        The width of the window: it spans `2**bits` bytes.

    Returns
    -------
    bool
        True when no region crosses a multiple of the window.
    """
    return all(
        base >> bits == (base + size - 1) >> bits for _, base, size in regions
    )


def window_bits(
    rom: tuple[str, int, int] | None, ram: tuple[str, int, int] | None
) -> int | None:
    """Find the narrowest tag window that holds the regions.

    Parameters
    ----------
    rom : tuple of (str, int, int) or None
        The instruction memory region, when named.
    ram : tuple of (str, int, int) or None
        The data memory region, when named.

    Returns
    -------
    int or None
        The smallest width from `MIN_WINDOW_BITS` (64 MiB) to
        `MAX_WINDOW_BITS` (512 MiB) such that each region sits in one
        aligned window of `2**width` bytes; None when none does.
    """
    regions = [r for r in (rom, ram) if r]
    for bits in range(MIN_WINDOW_BITS, MAX_WINDOW_BITS + 1):
        if _fits(regions, bits):
            return bits
    return None


def cache_window_bits(platform: dict[str, Any]) -> int:
    """Name the tag window that the map of the platform needs.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    int
        The width in bits of the window of the tag of the caches
        (`MIN_WINDOW_BITS` when no region needs more, and also when the
        regions fit no window, which `problems` rejects under a cache),
        never above `address_bits`: a platform whose address space is
        narrower than the window has the whole space as its window.
    """
    found = window_bits(
        region_span(platform, "instr"), region_span(platform, "data")
    )
    bits = MIN_WINDOW_BITS if found is None else found
    return min(bits, address_bits(platform))


def _window_problems(
    memory: Memory,
    rom: tuple[str, int, int] | None,
    ram: tuple[str, int, int] | None,
) -> list[Mismatch]:
    """Check each region fits one aligned window of the cache tag."""
    if not (memory.mem_l1i or memory.mem_l1d):
        return []
    if window_bits(rom, ram) is not None:
        return []
    return [
        _problem(
            f"region {name} does not fit one aligned "
            f"{1 << (MAX_WINDOW_BITS - 20)} MiB window, "
            "which the tag of the caches needs"
        )
        for name, base, size in (r for r in (rom, ram) if r)
        if not _fits([(name, base, size)], MAX_WINDOW_BITS)
    ]


def _bus_problems(memory: Memory) -> list[Mismatch]:
    """Check that each cache sits over a memory on the bus (V-C1, V-C2).

    Parameters
    ----------
    memory : Memory
        The choice.

    Returns
    -------
    list of Mismatch
        V-C1 when the instruction cache has the instruction memory
        inside the core and V-C2 when the data cache has the data memory
        inside the core: each cache belongs to a region and needs it on
        the bus (`MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`).
    """
    return [
        _problem(f"{code} {name} needs memory.{side}.on_bus: true")
        for code, name, side, wrong in (
            (
                "V-C1",
                "icache",
                "instructions",
                memory.mem_l1i and not memory.instr_external,
            ),
            (
                "V-C2",
                "dcache",
                "data",
                memory.mem_l1d and not memory.data_external,
            ),
        )
        if wrong
    ]


def _cache_problems(
    memory: Memory,
    rom: tuple[str, int, int] | None,
    ram: tuple[str, int, int] | None,
) -> list[Mismatch]:
    """Check what the memories on the bus and the tags impose (V3).

    The window of the region router of the SoC follows the end of the
    memória de instruções, so the size of the instruction memory has no
    limit of its own.

    Parameters
    ----------
    memory : Memory
        The choice.
    rom : tuple of (str, int, int) or None
        The instruction memory region, when named.
    ram : tuple of (str, int, int) or None
        The data memory region, when named.

    Returns
    -------
    list of Mismatch
        A cache over a memory off the bus and a region that fits no
        aligned window of the cache tag.
    """
    return _bus_problems(memory) + _window_problems(memory, rom, ram)


def _host_problems(
    memory: Memory,
    platform: dict[str, Any],
    ram: tuple[str, int, int] | None,
) -> list[Mismatch]:
    """Check the words the host shares behind a cache (V10).

    Parameters
    ----------
    memory : Memory
        The choice.
    platform : dict of {str: Any}
        The loaded platform.
    ram : tuple of (str, int, int) or None
        The data memory region, when named.

    Returns
    -------
    list of Mismatch
        A cache needs `reserved.fromhost`, in the last page of the data
        memory, which the cache bypasses.
    """
    if not (memory.mem_l1i or memory.mem_l1d):
        return []
    reserved = platform_dict(platform, "reserved")
    if "fromhost" not in reserved:
        return [
            _problem(
                "a cache needs reserved.fromhost, the page it bypasses "
                "for the words the host writes"
            )
        ]
    if ram is None:
        return []
    last = (ram[1] + ram[2] - PAGE) // PAGE
    if evaluate(reserved["fromhost"]["base"]) // PAGE != last:
        return [
            _problem(
                "reserved.fromhost is not in the last 4 KiB page of the "
                f"data memory {ram[0]}, the page a cache "
                "bypasses"
            )
        ]
    return []


def _legacy_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Reject the old external flags of `generate.vhdl` beside `memory`.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of Mismatch
        One per `instr_external` or `data_external` found.
    """
    vhdl = cast(
        dict[str, Any], platform_dict(platform, "generate").get("vhdl") or {}
    )
    return [
        _problem(
            f"generate.vhdl.{key} cannot sit beside memory, which derives it"
        )
        for key in ("instr_external", "data_external")
        if key in vhdl
    ]


def _flash_ctrl_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Reject the FLASH controller over instructions only JTAG writes.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of Mismatch
        One when `FLASH_CTRL` is a peripheral and the instruction memory
        is the sdram or the sram: the core cannot erase or program
        those, so the peripheral would have no chip to command.
    """
    if _rom_device(platform) not in WINDOWLESS_ROM_DEVICES:
        return []
    if any(p.get("name") == "FLASH_CTRL" for p in peripheral_list(platform)):
        return [
            _problem(
                "FLASH_CTRL needs an instruction memory the core can "
                "program (nor or emulated); one in the sdram or the sram "
                "is written only through the debug port"
            )
        ]
    return []


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Check the memory choice against the map.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of Mismatch
        Empty when the platform has no `memory` or it is valid.
    """
    memory, found = read(platform)
    if memory is None or found:
        return found
    rom = region_span(platform, "instr")
    ram = region_span(platform, "data")
    return (
        _legacy_problems(platform)
        + _cache_problems(memory, rom, ram)
        + _host_problems(memory, platform, ram)
        + _flash_ctrl_problems(platform)
    )


def notes(platform: dict[str, Any]) -> list[str]:
    """List the remarks the choice deserves, which are not errors.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of str
        The pins that no group has, the required roles without a pin
        and the path that peripherals need in every combination.
    """
    found = [str(note) for note in platform.get("_group_notes", [])]
    if resolve(platform) is not None and peripheral_list(platform):
        found.append(
            "peripherals need the external bus path to the "
            "interconnect in every combination"
        )
    return found


def addr_width_names(platform: dict[str, Any]) -> list[str]:
    """Name the memories whose address width the simulation receives.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of str
        `config.addr_widths` when the platform lists it; otherwise,
        with a `memory` choice, the boot memory and each internal memory
        (an external one is a chip that the top sizes by itself);
        otherwise empty.
    """
    listed = platform_dict(platform, "config").get("addr_widths")
    if listed is not None:
        return [str(name) for name in listed]
    memory = resolve(platform)
    if memory is None:
        return []
    return ["boot_memory"] + [
        name
        for name, external in (
            ("instr", memory.instr_external),
            ("data", memory.data_external),
        )
        if not external
    ]


def parameters(platform: dict[str, Any]) -> dict[str, str | bool]:
    """Name the generics of the simulation top that the choice fixes.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    dict of {str: str or bool}
        `INSTR_ON_BUS`, `DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`,
        `MEM_L1I_SIZE_BITS` and `MEM_L1D_SIZE_BITS`, and
        `CACHE_WINDOW_BITS` when the map needs a window wider than the
        default of the caches (64 MiB); empty without a `memory`.
    """
    memory = resolve(platform)
    if memory is None:
        return {}
    window = cache_window_bits(platform)
    wide = (
        {"CACHE_WINDOW_BITS": str(window)} if window > MIN_WINDOW_BITS else {}
    )
    return wide | {
        "INSTR_ON_BUS": memory.instr_external,
        "DATA_ON_BUS": memory.data_external,
        "MEM_L1I": memory.mem_l1i,
        "MEM_L1D": memory.mem_l1d,
        "MEM_L1I_SIZE_BITS": str(memory.mem_l1i_size_bits),
        "MEM_L1D_SIZE_BITS": str(memory.mem_l1d_size_bits),
    }


def externals(
    spec: dict[str, Any], memory: Memory | None
) -> tuple[bool | None, bool | None]:
    """Find whether the two memories are external.

    Parameters
    ----------
    spec : dict of {str: Any}
        The `generate.vhdl` section, which may fix `instr_external` and
        `data_external` when the platform has no `memory`.
    memory : Memory or None
        The memory choice, which takes over when there is one.

    Returns
    -------
    tuple of (bool or None, bool or None)
        The instruction memory and the data memory; None where nothing
        fixes the choice.
    """
    if memory is not None:
        return memory.instr_external, memory.data_external
    rom = spec.get("instr_external")
    ram = spec.get("data_external")
    return (
        None if rom is None else bool(rom),
        None if ram is None else bool(ram),
    )


def vhdl_lines(memory: Memory, window: int = MIN_WINDOW_BITS) -> str:
    """Write the VHDL constants of the caches.

    Parameters
    ----------
    memory : Memory
        The choice.
    window : int, optional
        The width of the tag window (see `cache_window_bits`).

    Returns
    -------
    str
        `MEM_L1I`, `MEM_L1D`, `MEM_L1I_SIZE_BITS`,
        `MEM_L1D_SIZE_BITS`, `MEM_L1I_WINDOW_BITS` and
        `MEM_L1D_WINDOW_BITS`, each with its comment.
    """
    rows = (
        (
            "Existe cache de instruções.",
            "MEM_L1I",
            "boolean",
            memory.mem_l1i,
        ),
        ("Existe cache de dados.", "MEM_L1D", "boolean", memory.mem_l1d),
        (
            "Tamanho da cache de instruções, em bits (256 se não existe).",
            "MEM_L1I_SIZE_BITS",
            "positive",
            memory.mem_l1i_size_bits,
        ),
        (
            "Tamanho da cache de dados, em bits (256 se não existe).",
            "MEM_L1D_SIZE_BITS",
            "positive",
            memory.mem_l1d_size_bits,
        ),
        (
            "Largura da janela de endereços da cache de instruções, em bits: "
            "a tag guarda os bits abaixo dela (26 é 64 MiB, 27 é 128 MiB).",
            "MEM_L1I_WINDOW_BITS",
            "natural",
            window,
        ),
        (
            "Largura da janela de endereços da cache de dados, em bits: "
            "a tag guarda os bits abaixo dela (26 é 64 MiB, 27 é 128 MiB).",
            "MEM_L1D_WINDOW_BITS",
            "natural",
            window,
        ),
    )
    return "".join(
        f"\t-- {comment}\n"
        f"\tconstant {name:<19} : {kind:<8} := "
        f"{str(value).lower() if isinstance(value, bool) else value};\n"
        for comment, name, kind, value in rows
    )


def _rom_device(platform: dict[str, Any]) -> str | None:
    """Read the device the instruction memory is made of.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    str or None
        The `device` of `memory.rom` (`nor`, `sdram`, ...), or None when
        the platform does not name one.
    """
    section = platform_dict(platform, "memory")
    rom = section.get("instr")
    if not isinstance(rom, dict):
        return None
    device = cast("dict[str, Any]", rom).get("device")
    return None if device is None else str(device)
