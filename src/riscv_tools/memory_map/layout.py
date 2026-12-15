"""The memory layout of a platform, written in blocks.

The platform YAML describes the memories of the core in a `memory`
block with three fixed names, and its peripherals as a mapping by name:

```yaml
memory:
  boot:                  # executable, always at address 0
    base: 0x00000000
    size: 4K
    storage: lut         # omitted means block (the blocks of RAM)
  instructions:          # executable; one or several segments
    - type: emulated     # flash, sdram, sram, onchip or emulated
      base: 0x00001000
      size: 252K
      on_bus: true       # reached through the bus (true) or the port
      latency:           # the emulated memory only
        first: 24
        next: 4
      sector_bytes: 4096
      storage: lut       # emulated or onchip; omitted means block
      offset: 0x1000     # sdram or sram: byte of the chip it starts at
      cache:             # present: the instruction cache exists
        size_bits: 32768
  data:                  # not executable; one or several segments
    - type: sdram
      base: 0x40000000
      size: 64M
      on_bus: true
      fetch: false       # sdram only: the port reaches the data memory
      cache:
        size_bits: 32768
peripherals:             # the order is the order of `<NAME>_INDEX`
  UART:
    base: 0xC0000000
    size: 16
```

`type` says what the memory is: `flash` (a NOR chip), `sdram`, `sram`,
`onchip` (blocks of the FPGA) or `emulated` (blocks of the FPGA with the
latency of a chip). `instructions` takes all five types, and `data`
takes all but `flash`, which the CPU does not write by an ordinary
access. `on_bus: false` means the core reads the memory straight from
its own port, and `on_bus: true` means it reads through the bus, so
`onchip` is `on_bus: false` and every other type (`emulated`, `sdram`,
`sram`, `flash`) is `on_bus: true`. `on_bus` is given in both segments
or in none (the choice then comes from `--memory`).

`offset` (optional, `sdram` only) is the byte of the chip where the
segment starts. Two segments that share the chip give it in both (see
`riscv_tools.memory_map.chip_split`).

The first instruction memory starts where the boot memory ends (with
the A and B banks also at the next flash sector), and a `base` that
leaves a hole there is refused. Both sides take several memories, within
the limits that `riscv_tools.memory_map.segments` states. The
instruction memories may sit anywhere above without overlapping, and so
may the data memories, which sit above all of them; a `base` left out
follows the segment before, and what lies between two memories is a hole
that reads zero.

The rest of the Tools reads the lists `regions` (`BOOT_MEMORY`, `FLASH`,
`RAM`), the section `memory` of the four choices (`rom`, `ram`,
`icache`, `dcache`) and the list `peripherals`, so `normalize_layout`
derives them. `FLASH` and `RAM` are the envelopes of the segments of
each side, which `riscv_tools.memory_map.segments` reads and the
platform keeps in `_segments`. The old keys are refused with the way to
migrate.
"""

from typing import Any, cast

from riscv_tools.memory_map import external_entry, groups, kinds
from riscv_tools.memory_map.direct import is_direct
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.segments import (
    SEGMENTS_KEY,
    STORAGES,
    envelope,
    mapping,
    read_segments,
)

BOOT = "BOOT_MEMORY"
INSTR = "INSTR"
DATA = "DATA"
_DEVICE = {"flash": "nor", "sdram": "sdram", "sram": "sram"}
_OF_DEVICE = {value: key for key, value in _DEVICE.items()}
_SIDES = (("instructions", "instr", "icache"), ("data", "data", "dcache"))
_OLD_MEMORY = ("rom", "ram", "icache", "dcache")
# The fields of a data cache that the layout carries to the segment.
_CACHE_KEYS = ("size_bits", "write_buffer", "scratch_kib", "scratch_base")


def _boot(raw: Any) -> dict[str, Any]:
    """Read `memory.boot`.

    Parameters
    ----------
    raw : Any
        The value.

    Returns
    -------
    dict of {str: Any}
        The region `BOOT_MEMORY`: `base`, `size`, read only and
        executable.

    Raises
    ------
    ValueError
        If it has other keys than `base`, `size` and `storage`, or the
        `storage` is not one of `STORAGES`.
    """
    block = mapping(raw, "memory.boot")
    for old in ("kind", "exec"):
        if old in block:
            raise ValueError(
                f"memory.boot.{old} no longer exists: boot and "
                "instructions are executable and data is not"
            )
    extra = sorted(set(block) - {"base", "size", "storage"})
    if extra or not {"base", "size"} <= set(block):
        raise ValueError("memory.boot takes base, size and storage")
    if block.get("storage", "block") not in STORAGES:
        raise ValueError(
            f"memory.boot.storage {block['storage']!r} must be one of "
            f"{list(STORAGES)}"
        )
    # `block` é o padrão e não é levado, como nos segmentos.
    region = {k: v for k, v in block.items() if k != "storage"}
    if block.get("storage") == "lut":
        region["storage"] = "lut"
    return {"name": BOOT, **region, "kind": "rom", "exec": True}


def _side(seg: dict[str, Any], where: str) -> dict[str, Any]:
    """Write the four-choice entry (`rom` or `ram`) of a segment.

    Parameters
    ----------
    seg : dict of {str: Any}
        The segment.
    where : str
        `memory.instructions` or `memory.data`, for the message.

    Returns
    -------
    dict of {str: Any}
        `external` and, by `type`, `backend` and `device`, with the
        `latency` and `sector_bytes` the segment has.

    Raises
    ------
    ValueError
        If a type outside the core is not on the bus.
    """
    kind = seg["type"]
    if kind != "onchip" and seg.get("on_bus") is not True:
        raise ValueError(f"{where}: type {kind} needs on_bus: true")
    entry: dict[str, Any] = {"external": seg["on_bus"]}
    if kind == "emulated":
        entry["backend"] = "emulado"
    elif kind in _DEVICE:
        entry |= {"backend": "dispositivo", "device": _DEVICE[kind]}
    for key in ("latency", "sector_bytes", "fetch"):
        if key in seg:
            entry[key] = seg[key]
    # `block` é o padrão e não é levado, para uma plataforma que o
    # escreve gerar o mesmo que uma que o omite.
    if seg.get("storage") == "lut":
        entry["storage"] = "lut"
    return entry


def _declared(segments: list[dict[str, Any]]) -> bool:
    """Say whether the platform declares the memory choice.

    Parameters
    ----------
    segments : list of dict of {str: Any}
        The segments of `instructions` and of `data`.

    Returns
    -------
    bool
        False when neither segment gives `on_bus` or a `cache`.

    Raises
    ------
    ValueError
        If only one segment gives `on_bus`, or a type outside the core
        comes without it.
    """
    given = ["on_bus" in seg for seg in segments]
    if not any(given) and not any("cache" in seg for seg in segments):
        if any(seg["type"] != "onchip" for seg in segments):
            raise ValueError("a type outside the core needs on_bus: true")
        return False
    if not all(given):
        raise ValueError("on_bus is given in both segments or in none")
    return True


def _behind_the_decoder(
    listed: list[dict[str, Any]],
) -> tuple[dict[str, Any], Any]:
    """Write the entry of a side of several whose first is `onchip`.

    The side sits on the bus, with the cache of the first segment that
    is not `onchip`; the block of the FPGA is an emulated memory. The
    `fetch`, of the data only, stays the one of the first segment.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        The segments, two or more.

    Returns
    -------
    tuple of (dict of {str: Any}, Any)
        The entry and the cache, None without one.
    """
    entry: dict[str, Any] = {"external": True, "backend": "emulado"}
    if "fetch" in listed[0]:
        entry["fetch"] = listed[0]["fetch"]
    # A memória dentro do núcleo é a primeira, e é ela que fica em
    # lógica.
    if listed[0].get("storage") == "lut":
        entry["storage"] = "lut"
    bus = (s for s in listed if not is_direct(s))
    return entry, next(bus, listed[0]).get("cache")


def _memory(sides: list[list[dict[str, Any]]]) -> dict[str, Any] | None:
    """Write the section `memory` of the four choices.

    Parameters
    ----------
    sides : list of list of dict of {str: Any}
        The segments of `instructions` and the ones of `data`.

    Returns
    -------
    dict of {str: Any} or None
        `rom`, `ram`, `icache` and `dcache`; None when neither segment
        gives `on_bus` or a `cache` (the choice is left out).

    Raises
    ------
    ValueError
        If only one segment gives `on_bus`, or a segment is outside the
        core without it.
    """
    if not _declared([seg for listed in sides for seg in listed]):
        return None
    out: dict[str, Any] = {}
    for listed, (side, old, cache) in zip(sides, _SIDES, strict=True):
        # A escolha e a cache são do lado, e o primeiro segmento as dá.
        entries = [_side(seg, f"memory.{side}") for seg in listed]
        out[old] = entries[0]
        have = listed[0].get("cache")
        if len(listed) > 1 and is_direct(listed[0]):
            out[old], have = _behind_the_decoder(listed)
        if have is None:
            out[cache] = {"enabled": False}
        else:
            block = mapping(have, f"memory.{side}.cache")
            out[cache] = {"enabled": True, **block}
    return out


def _gpio_roles(where: str, value: dict[str, Any]) -> list[str]:
    """Read `role` or `roles` of a block of the GPIO.

    Parameters
    ----------
    where : str
        The path of the entry, for the messages.
    value : dict of {str: Any}
        The entry.

    Returns
    -------
    list of str
        The roles.

    Raises
    ------
    ValueError
        If both or none of `role` and `roles` are written, or a role
        cannot be a GPIO.
    """
    if ("role" in value) == ("roles" in value):
        raise ValueError(f"{where} needs exactly one of role and roles")
    raw = value["roles"] if "roles" in value else [value["role"]]
    listed = [str(role) for role in cast("list[Any]", raw)]
    bad = [role for role in listed if role not in groups.ROLES]
    if bad or not listed:
        raise ValueError(
            f"{where} role {bad or listed} must be one of {list(groups.ROLES)}"
        )
    return listed


def _block_roles(where: str, kind: str, value: dict[str, Any]) -> list[str]:
    """Read the roles of a block of groups.

    Parameters
    ----------
    where : str
        The path of the entry, for the messages.
    kind : str
        `gpio` or `seg_display`.
    value : dict of {str: Any}
        The entry.

    Returns
    -------
    list of str
        `role` or `roles`; `display` for a `seg_display`.

    Raises
    ------
    ValueError
        If the roles are missing, unknown or both written.
    """
    if kind == "seg_display":
        if "roles" in value or value.get("role", "display") != "display":
            raise ValueError(f"{where} shows only the role display")
        return ["display"]
    return _gpio_roles(where, value)


def _timer(name: str, value: dict[str, Any]) -> dict[str, Any]:
    """Read one entry of `kind: timer`.

    Parameters
    ----------
    name : str
        The key of the entry.
    value : dict of {str: Any}
        The entry.

    Returns
    -------
    dict of {str: Any}
        The entry with its `name`, `kind`, `base` and `size`.

    Raises
    ------
    ValueError
        If `base` or `size` is missing or the entry has another key.
    """
    where = f"peripherals.{name}"
    extra = sorted(set(value) - {"kind", "base", "size"})
    if extra:
        raise ValueError(f"{where} has unknown keys {extra}")
    for key in ("base", "size"):
        if key not in value:
            raise ValueError(f"{where}.{key} is required")
    return {"name": name, **value}


def _peripheral(name: str, value: dict[str, Any]) -> dict[str, Any]:
    """Read one entry of `peripherals`.

    Parameters
    ----------
    name : str
        The key of the entry.
    value : dict of {str: Any}
        The entry.

    Returns
    -------
    dict of {str: Any}
        The entry with its `name`; a block of groups (`kind`) has
        `roles` as a list and no `size`.

    Raises
    ------
    ValueError
        If a block of groups is not well formed.
    """
    if "kind" not in value:
        return {"name": name, **value}
    where = f"peripherals.{name}"
    kind = value["kind"]
    if kind not in kinds.KINDS:
        raise ValueError(f"{where}.kind must be one of {list(kinds.KINDS)}")
    if kind == kinds.KIND_TIMER:
        return _timer(name, value)
    if kind in kinds.EXTERNAL:
        return external_entry.entry(name, value)
    extra = sorted(set(value) - {"kind", "role", "roles", "base", "groups"})
    if "size" in value:
        raise ValueError(
            f"{where}.size is derived from the groups (64 bytes each): "
            "do not write it"
        )
    if extra:
        raise ValueError(f"{where} has unknown keys {extra}")
    for key in ("base", "groups"):
        if key not in value:
            raise ValueError(f"{where}.{key} is required")
    return {
        "name": name,
        "kind": kind,
        "roles": _block_roles(where, kind, value),
        "base": value["base"],
        "groups": value["groups"],
    }


def _peripherals(raw: Any) -> list[dict[str, Any]]:
    """Turn the mapping of peripherals into the list the Tools read.

    Parameters
    ----------
    raw : Any
        The value of `peripherals`: a mapping by name, in file order.

    Returns
    -------
    list of dict of {str: Any}
        One entry per peripheral, with `name`, `base` and `size`, in the
        order of the file, which is the order of `<NAME>_INDEX`.

    Raises
    ------
    ValueError
        If `peripherals` is a list (the old form) or an entry is not a
        mapping.
    """
    if raw is None or raw == []:
        return []
    if isinstance(raw, list):
        raise ValueError(
            "peripherals is no longer a list: write a mapping by name, "
            "`UART:` with `base:` and `size:` below it, in the order of "
            "the indexes"
        )
    block = mapping(raw, "peripherals")
    return [
        _peripheral(str(name), mapping(value, f"peripherals.{name}"))
        for name, value in block.items()
    ]


def normalize_layout(data: dict[str, Any]) -> None:
    """Derive `regions`, `memory` and `peripherals` for the Tools.

    Parameters
    ----------
    data : dict of {str: Any}
        The platform as read, changed in place.

    Raises
    ------
    ValueError
        If the platform has the old `regions` list or the old four
        choices in `memory`, or a block is not valid.
    """
    if "regions" in data:
        raise ValueError(
            "regions is no longer accepted: write the memory block with "
            "`boot`, `instructions` and `data` (the boot, instruction and "
            "data regions become those three; `kind` and `exec` are gone)"
        )
    if "peripherals" in data:
        data["peripherals"] = _peripherals(data["peripherals"])
    if "memory" not in data:
        return
    block = mapping(data["memory"], "memory")
    old = [key for key in _OLD_MEMORY if key in block]
    if old:
        raise ValueError(
            f"memory.{old[0]} is no longer accepted: rom becomes the "
            "segment of `instructions`, ram the one of `data`, `external` "
            "becomes `on_bus`, backend and device become `type`, and "
            "icache and dcache become `cache` of the segment"
        )
    unknown = sorted(set(block) - {"boot", "instructions", "data"})
    if unknown or len(block) != len(("boot", "instructions", "data")):
        raise ValueError("memory takes boot, instructions and data")
    boot = _boot(block["boot"])
    flash = cast("dict[str, Any]", data.get("instr_banks") or {})
    boot_end = evaluate(boot["base"]) + evaluate(boot["size"])
    banked = bool(flash.get("banks"))
    code = read_segments(
        block["instructions"], "instructions", boot_end, banked
    )
    inst = envelope(code, "instructions")
    code_end = evaluate(inst["base"]) + evaluate(inst["size"])
    sides = {
        "instructions": code,
        "data": read_segments(
            block["data"], "data", boot_end, banked, code_end
        ),
    }
    ram = envelope(sides["data"], "data")
    data["regions"] = [
        boot,
        {"name": INSTR, **inst, "kind": "rom", "exec": True},
        {"name": DATA, **ram, "kind": "ram"},
    ]
    data[SEGMENTS_KEY] = sides
    choice = _memory(list(sides.values()))
    if choice is None:
        del data["memory"]
    else:
        data["memory"] = choice


def _carried(source: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    """Copy the listed keys that the source has."""
    return {k: source[k] for k in keys if k in source}


def _segment_of(
    region: dict[str, Any], entry: dict[str, Any] | None, cache: Any
) -> dict[str, Any]:
    """Write a segment from a region and its four-choice entries.

    Parameters
    ----------
    region : dict of {str: Any}
        The region.
    entry : dict of {str: Any} or None
        The `rom` or `ram` entry; None without a `memory` choice.
    cache : Any
        The `icache` or `dcache` entry, or None.

    Returns
    -------
    dict of {str: Any}
        The segment.
    """
    seg: dict[str, Any] = {"type": "onchip"}
    seg |= {"base": region["base"], "size": region["size"]}
    if "offset" in region:
        seg["offset"] = region["offset"]
    if entry is None:
        return seg
    device = entry.get("device")
    if entry.get("backend") == "emulado":
        seg["type"] = "emulated"
    elif device in _OF_DEVICE:
        seg["type"] = _OF_DEVICE[device]
    seg["on_bus"] = entry["external"]
    seg |= _carried(entry, ("latency", "sector_bytes", "fetch", "storage"))
    if cache and cache.get("enabled"):
        seg["cache"] = _carried(cache, _CACHE_KEYS)
    return seg


def _memory_block(
    regions: list[dict[str, Any]], choice: Any
) -> dict[str, Any]:
    """Write the `memory` block of a platform of the internal form.

    Parameters
    ----------
    regions : list of dict of {str: Any}
        The boot, instruction memory and data memory regions, in that
        order.
    choice : Any
        The section of the four choices, or None.

    Returns
    -------
    dict of {str: Any}
        `boot`, `instructions` and `data`.
    """
    old = cast("dict[str, Any]", choice or {})
    boot = _carried(regions[0], ("base", "size", "storage"))
    return {
        "boot": boot,
        "instructions": [
            _segment_of(regions[1], old.get("instr"), old.get("icache"))
        ],
        "data": [_segment_of(regions[2], old.get("data"), old.get("dcache"))],
    }


def _written(entry: dict[str, Any]) -> dict[str, Any]:
    """Write one peripheral as the file has it.

    Parameters
    ----------
    entry : dict of {str: Any}
        The peripheral of the internal form.

    Returns
    -------
    dict of {str: Any}
        Without `name`; a block of groups also without the derived
        `size` and `plan`, and with `role` or `roles`.
    """
    out = {k: v for k, v in entry.items() if k != "name"}
    if not kinds.is_group_block(entry):
        return out
    for key in ("size", "plan", "roles"):
        out.pop(key, None)
    roles = entry["roles"]
    if entry["kind"] == "gpio":
        out["role" if len(roles) == 1 else "roles"] = (
            roles[0] if len(roles) == 1 else roles
        )
    return out


def _peripheral_map(items: Any) -> dict[str, dict[str, Any]]:
    """Write the list of peripherals as a mapping by name.

    Parameters
    ----------
    items : Any
        The list, in the internal form.

    Returns
    -------
    dict of {str: dict of {str: Any}}
        The entries without `name`, in the order of the list.
    """
    return {
        str(p["name"]): _written(p)
        for p in cast("list[dict[str, Any]]", items)
    }


def to_layout(platform: dict[str, Any]) -> dict[str, Any]:
    """Write a platform of the internal form in the block form.

    Parameters
    ----------
    platform : dict of {str: Any}
        A platform with the list `regions` (boot, instruction memory and
        data memory, in that order), the optional section `memory` of
        the four choices and the list `peripherals`.

    Returns
    -------
    dict of {str: Any}
        A copy with `memory` in blocks and `peripherals` as a mapping.
    """
    derived = ("regions", SEGMENTS_KEY)
    out = {k: v for k, v in platform.items() if k not in derived}
    regions = cast("list[dict[str, Any]]", platform.get("regions") or [])
    if regions:
        out["memory"] = _memory_block(regions, platform.get("memory"))
    if "peripherals" in out:
        out["peripherals"] = _peripheral_map(out["peripherals"])
    return out
