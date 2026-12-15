"""Turn the banks A and B of the FLASH on and off.

A platform has banks while `flash.banks` lists them. Everything else
that tells the two cases apart follows from that one section.
"""

import re
from pathlib import PurePosixPath
from typing import Any, cast

from ruamel.yaml.comments import CommentedMap

from riscv_tools.app_api.envelope import ApiError
from riscv_tools.app_api.yaml_doc import to_json, to_yaml
from riscv_tools.memory_map import evaluate
from riscv_tools.memory_map.banks import bank_step
from riscv_tools.memory_map.segments import instructions_start
from riscv_tools.new_project.layout import flash_banks, size_text
from riscv_tools.new_project.spec import ASIC, SIMULATION

AUTO_BANKS = "auto"
_REGION = "INSTR"
_BANK_SPECS = re.compile(r"-bank-[ab]\.specs$")
_BANKS_INCLUDE = '#include "flash_banks.h"\n'
_CONFIG_INCLUDE = '#include "boot_config.h"\n'


def has_banks(document: dict[str, Any]) -> bool:
    """Tell whether a platform splits its FLASH into banks."""
    flash = cast("dict[str, Any]", document.get("flash") or {})
    return bool(flash.get("banks"))


def _flow(values: dict[str, Any]) -> CommentedMap:
    """Make a mapping written in one line."""
    made: Any = to_yaml(values)
    made.fa.set_flow_style()
    return cast("CommentedMap", made)


def default_base(document: dict[str, Any]) -> int | None:
    """Give where the first instruction memory without a base starts.

    Parameters
    ----------
    document : dict of {str: Any}
        The platform, as JSON.

    Returns
    -------
    int or None
        The end of the boot memory, or the next flash sector with the
        banks; None without a boot memory.
    """
    memory = cast("dict[str, Any]", document.get("memory") or {})
    boot = cast("dict[str, Any]", memory.get("boot") or {})
    if "base" not in boot or "size" not in boot:
        return None
    end = int(evaluate(boot["base"])) + int(evaluate(boot["size"]))
    return instructions_start(end, has_banks(document))


def _instructions(document: dict[str, Any]) -> tuple[int, int, int]:
    """Give base, size and sector of the first instruction memory.

    A base left out is where `memory_map.segments` puts it.
    """
    memory = cast("dict[str, Any]", document.get("memory") or {})
    listed = cast("list[dict[str, Any]]", memory.get("instructions") or [{}])
    first = listed[0]
    base = first.get("base", default_base(document))
    if base is None or "size" not in first:
        raise ApiError(
            "invalid_request",
            "flash.banks: auto needs memory.instructions with base and size",
        )
    return (
        int(evaluate(base)),
        int(evaluate(first["size"])),
        bank_step(first),
    )


def place_banks(document: CommentedMap) -> None:
    """Replace `flash.banks: auto` by the banks A and B of the FLASH.

    Parameters
    ----------
    document : CommentedMap
        The document with the changes of the request.

    Raises
    ------
    ApiError
        `invalid_request` for a platform without a board or without an
        instruction memory to split.
    """
    found = cast("dict[str, Any]", to_json(document))
    flash = cast("dict[str, Any]", found.get("flash") or {})
    if flash.get("banks") != AUTO_BANKS:
        return
    if found.get("target") in (SIMULATION, ASIC):
        raise ApiError(
            "invalid_request",
            "only a platform of a board has banks of the instruction memory",
        )
    section: Any = document["flash"]
    if "region" not in section:
        # A seção que o pedido criou vai para onde o `new-project` a
        # escreve, depois de `boot`.
        keys = [str(key) for key in document]
        position = keys.index("boot") + 1 if "boot" in keys else len(keys)
        document.pop("flash")
        document.insert(position, "flash", section)
        section.insert(0, "region", _REGION)
    section["banks"] = [
        _flow(
            {
                "name": bank.name,
                "base": f"0x{bank.base:08X}",
                "size": size_text(bank.size),
            }
        )
        for bank in flash_banks(*_instructions(found))
    ]


def entry_address(document: dict[str, Any]) -> str:
    """Give where the boot jumps without banks: the FLASH base."""
    return f"0x{_instructions(document)[0]:08X}"


def generated_entries(specs: dict[str, Any]) -> dict[str, Any]:
    """Give the `generate` entries a platform with banks adds.

    Parameters
    ----------
    specs : dict of {str: Any}
        The `generate.specs` entry, whose folder and options the bank
        files share.

    Returns
    -------
    dict of {str: Any}
        `bank_specs` and `banks_h`.
    """
    path = PurePosixPath(str(specs["path"]))
    # A chave segue a que o documento usa para a região das instruções.
    key = "rom" if "rom" in specs else "instr"
    listed = [
        _flow(
            {
                **specs,
                "path": str(path.with_name(f"{path.stem}-bank-{name}.specs")),
                key: f"BANK_{name.upper()}_PAYLOAD",
            }
        )
        for name in ("a", "b")
    ]
    header = str(path.with_name("flash_banks.h"))
    return {"bank_specs": listed, "banks_h": _flow({"path": header})}


def _bank_a_specs(document: dict[str, Any]) -> str | None:
    """Find the specs file that links a program for bank A."""
    generate = cast("dict[str, Any]", document.get("generate") or {})
    listed = cast("list[dict[str, Any]]", generate.get("bank_specs") or [])
    for entry in listed:
        if entry.get("instr", entry.get("rom")) == "BANK_A_PAYLOAD":
            return str(entry["path"])
    return None


def follow_config(config: CommentedMap, document: dict[str, Any]) -> None:
    """Point a `config.yaml` at a bank, or at the whole FLASH.

    Parameters
    ----------
    config : CommentedMap
        The config, changed in place when the banks of the platform
        just turned on or off.
    document : dict of {str: Any}
        The platform, as JSON.
    """
    generate = cast("dict[str, Any]", document.get("generate") or {})
    plain = cast("dict[str, Any]", generate.get("specs") or {}).get("path")
    toolchain: Any = config.get("toolchain") or {}
    current = str(toolchain.get("specs", ""))
    if not has_banks(document):
        config.pop("flash_image", None)
        if plain is not None and _BANK_SPECS.search(current):
            toolchain["specs"] = str(plain)
        return
    banked = _bank_a_specs(document)
    if banked is None or current != str(plain):
        return
    toolchain["specs"] = banked
    if "flash_image" not in config:
        position = list(config).index("toolchain") + 1
        image = _flow({"bank": "A", "version": 1})
        config.insert(position, "flash_image", image)


def follow_boot_memory(text: str, banks: bool) -> str:
    """Include the header of the banks only while there are banks.

    The common loader chooses between the banks when that header is
    included and jumps to `boot.entry` without it, so a leftover header
    must not be included.

    Parameters
    ----------
    text : str
        The `boot_memory.S` of the platform.
    banks : bool
        Whether the platform has banks.

    Returns
    -------
    str
        The new text.
    """
    if not banks:
        return text.replace(_BANKS_INCLUDE, "")
    if _BANKS_INCLUDE in text:
        return text
    return text.replace(_CONFIG_INCLUDE, _BANKS_INCLUDE + _CONFIG_INCLUDE)
