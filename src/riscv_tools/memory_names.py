"""The two spellings of the instruction memory and the data memory.

This module is the transition from the names of a technology (`FLASH`,
`ROM`, `RAM`) to the names of what each memory holds (instructions and
data), and **step 1.6 removes it**. Nothing else in the Tools knows the
two spellings.

Inside the Tools the names are still the earlier ones: the region
`FLASH` or `RAM`, the key `rom_base`, the constant `RAM_END`. So:

- what a user writes with the names by function (`instr`, `data`,
  `INSTR`, `DATA`) is rewritten to the inner name as it is read, and the
  earlier spellings keep working without being announced;
- what the Tools write follows the RTL next to it (`OLD`, `BOTH` or
  `NEW`, from the default `config_pkg` of the workspace), so that a
  repository that has not moved gets the same bytes as before and one
  that has moved sees only the names by function.

To remove it: make the names by function the inner ones (templates,
keys and regions), then delete this module and its callers.
"""

import re
from collections.abc import Mapping
from typing import Any, cast

from riscv_tools import names

# Estado do RTL ao redor de um arquivo gerado.
OLD = "old"  # só declara os nomes anteriores
BOTH = "both"  # declara os dois
NEW = "new"  # só declara os nomes por função

# Nome interno da região e nome por função.
REGIONS = {"FLASH": "INSTR", "RAM": "DATA"}
_SIDES = {"rom": "instr", "ram": "data"}


def _keys(*pairs: str) -> dict[str, str]:
    """Build a table of keys from `rom_x` and `ram_x` names."""
    return {
        old: re.sub(r"^(rom|ram)", lambda m: _SIDES[m[1]], old)
        for old in pairs
    }


# Chaves das seções de um `config.yaml`.
CONFIG_KEYS: dict[str, dict[str, str]] = {
    "memory": _keys(
        "rom_base",
        "rom_words",
        "rom_origin",
        "rom_first_end",
        "rom_emulated",
        "ram_base",
        "ram_words",
        "ram_segments",
        "ram_storage",
    ),
    "quartus": _keys(
        "rom_mem_instances",
        "rom_mem_names",
        "rom_mif_target",
        "rom_write_method",
        "ram_mem_instance",
        "ram_mem_name",
        "ram_backend",
    ),
    "act": _keys(
        "ram_base", "ram_tests", "ram_target_config", "ram_extensions"
    ),
}

# Generics das entidades de simulação e do SoC, em minúsculas.
GENERICS: dict[str, str] = {
    **_keys(
        "rom_file",
        "ram_file",
        "rom_external",
        "ram_external",
        "rom_addr_width",
        "ram_addr_width",
        "rom_size_bytes",
        "ram_size_bytes",
        "rom_end_kib",
        "ram_base_kib",
        "ram_end_kib",
        "ram_chip_offset",
    ),
    "rom_storage_origin_kib": "instr_storage_origin_kib",
}

# Variáveis de ambiente que os testbenches leem.
_ENVIRONMENT = {"ROM_HEX": "INSTR_HEX", "RAM_BASE": "DATA_BASE"}

# Nomes de instância do editor de memória (4 caracteres).
_INSTANCES = {"FLASH": "INST", "RAM": "DATA"}

# Comandos da linha de comando: o nome anterior e o atual.
COMMANDS = {
    "write-rom": "write-instr",
    "zero-ram": "zero-data",
    "dump-ram": "dump-data",
    "load-ram": "load-data",
    "load-flash": "load-instr",
}
_VALUED_OPTIONS = frozenset(
    {
        "--config",
        "--root",
        "--profile",
        "--memory",
        "--board",
        "--board-id",
        "--cable",
    }
)


def current_argv(argv: list[str]) -> list[str]:
    """Rewrite an earlier command name in the arguments.

    Parameters
    ----------
    argv : list of str
        The arguments after the program name.

    Returns
    -------
    list of str
        The same arguments; the first positional one, the command, under
        its current name.
    """
    skip = False
    for position, argument in enumerate(argv):
        if skip:
            skip = False
        elif argument in _VALUED_OPTIONS:
            skip = True
        elif not argument.startswith("-"):
            return [
                *argv[:position],
                COMMANDS.get(argument, argument),
                *argv[position + 1 :],
            ]
    return list(argv)


def region(name: str) -> str:
    """Give the inner name of a region written either way.

    Parameters
    ----------
    name : str
        `INSTR`, `DATA`, an inner name or any other region.

    Returns
    -------
    str
        The inner name.
    """
    return next((old for old, new in REGIONS.items() if new == name), name)


def shown(name: str) -> str:
    """Give the spelling a message prints for a region or for a side.

    Parameters
    ----------
    name : str
        `FLASH`, `RAM`, `rom`, `ram` or any other name.

    Returns
    -------
    str
        `INSTR`, `DATA`, `instr`, `data` or `name` itself.
    """
    return (REGIONS | _SIDES).get(name, name)


def side(key: str) -> str:
    """Give the inner spelling (`rom`, `ram`) of `instr` or `data`."""
    return next((old for old, new in _SIDES.items() if new == key), key)


def _renamed(
    mapping: Any, table: Mapping[str, str], where: str
) -> dict[str, Any]:
    """Give the inner keys of a mapping, or an empty one."""
    if not isinstance(mapping, dict):
        return {}
    return names.with_current_keys(
        cast("dict[str, Any]", mapping), table, where
    )


def current_config(data: dict[str, Any]) -> None:
    """Rewrite the keys of one config file to the inner spelling.

    Parameters
    ----------
    data : dict of {str: Any}
        The file as read, changed in place.

    Raises
    ------
    ValueError
        If the two spellings of a key have different values.
    """
    for section, table in CONFIG_KEYS.items():
        if isinstance(data.get(section), dict):
            data[section] = _renamed(data[section], table, section)
    memory = data.get("memory")
    if isinstance(memory, dict):
        entry = cast("dict[str, Any]", memory)
        if isinstance(entry.get("sdram_windows"), dict):
            windows = cast("dict[str, Any]", entry["sdram_windows"])
            entry["sdram_windows"] = {
                region(name): window for name, window in windows.items()
            }


# Chaves de uma entrada de `generate` e das escolhas de `config`.
_GENERATE_KEYS = {
    "rom": "instr",
    "ram": "data",
    "ram_limit": "data_limit",
    "rom_external": "instr_external",
    "ram_external": "data_external",
}


def _current_entry(entry: Any, where: str) -> Any:
    """Give the inner keys and regions of one entry of the platform."""
    if not isinstance(entry, dict):
        return entry
    found = _renamed(entry, _GENERATE_KEYS, where)
    for key in ("rom", "ram", "region"):
        if isinstance(found.get(key), str):
            found[key] = region(found[key])
    if isinstance(found.get("addr_widths"), list):
        found["addr_widths"] = [
            side(str(name)) for name in cast("list[Any]", found["addr_widths"])
        ]
    return found


def _current_check(check: Any) -> Any:
    """Name the inner region in the `expect` of a check."""
    if not isinstance(check, dict):
        return check
    entry = cast("dict[str, Any]", check)
    expect = entry.get("expect")
    if not isinstance(expect, str):
        return entry
    for old, new in REGIONS.items():
        expect = re.sub(rf"\b{new}\.", f"{old}.", expect)
    return {**entry, "expect": expect}


def current_platform(data: dict[str, Any]) -> None:
    """Rewrite a platform to the inner spelling of the two memories.

    Parameters
    ----------
    data : dict of {str: Any}
        The platform as read, changed in place.

    Raises
    ------
    ValueError
        If the two spellings of a key have different values.
    """
    for key in ("config", "flash"):
        if key in data:
            data[key] = _current_entry(data[key], key)
    if isinstance(data.get("generate"), dict):
        data["generate"] = {
            name: [
                _current_entry(e, f"generate.{name}")
                for e in cast("list[Any]", entry)
            ]
            if isinstance(entry, list)
            else _current_entry(entry, f"generate.{name}")
            for name, entry in cast("dict[str, Any]", data["generate"]).items()
        }
    if isinstance(data.get("checks"), list):
        data["checks"] = [
            _current_check(c) for c in cast("list[Any]", data["checks"])
        ]


def environment(env: dict[str, str]) -> dict[str, str]:
    """Add the current name of each variable the testbenches read.

    Parameters
    ----------
    env : dict of {str: str}
        The environment of a simulation.

    Returns
    -------
    dict of {str: str}
        The same, with `INSTR_HEX` and `DATA_BASE` worth the earlier
        variables.
    """
    return env | {
        new: env[old] for old, new in _ENVIRONMENT.items() if old in env
    }


def both_keys(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Add the current spelling of each `rom_x` and `ram_x` key.

    The JSON answers that another program reads carry both until it
    reads the current ones.

    Parameters
    ----------
    mapping : mapping of {str: Any}
        The answer, with the inner keys.

    Returns
    -------
    dict of {str: Any}
        The same, plus `instr_x` and `data_x`.
    """
    return dict(mapping) | {
        _keys(key)[key]: value
        for key, value in mapping.items()
        if key.startswith(("rom_", "ram_"))
    }


def other_instance(name: str) -> str | None:
    """Give the other name a memory instance may have in a bitstream.

    Parameters
    ----------
    name : str
        A configured name, such as `INST` or `FLASH_MEM`.

    Returns
    -------
    str or None
        The name with the other spelling at its start; None when the
        name starts with neither.
    """
    pairs = _INSTANCES | {new: old for old, new in _INSTANCES.items()}
    return next(
        (
            other + name[len(prefix) :]
            for prefix, other in pairs.items()
            if name.startswith(prefix)
        ),
        None,
    )


def port(name: str) -> str:
    """Give the current name of a port of a direct memory.

    Parameters
    ----------
    name : str
        A port such as `o_flash_rden` or `i_ram_rdata`.

    Returns
    -------
    str
        `o_imem_rden`, `i_dmem_rdata` and so on; `name` for any other
        port, such as the ones of the FLASH controller.
    """
    if re.match(r"[io]_flash_(cmd|buf)_", name):
        return name
    renamed = re.sub(r"^([io])_(flash|rom)_", r"\1_imem_", name)
    return re.sub(r"^([io])_ram([a-z]?)_", r"\1_dmem\2_", renamed)


# Identificadores dos arquivos gerados que carregam o nome da memória.
_CONSTANT = re.compile(
    r"(?<![A-Za-z0-9_])(RV32_)?(FLASH|RAM)(\d*)_"
    r"(BASE_KIB|END_KIB|BASE|END|ON_BUS|STORAGE_BYTES|LAST_PAGE|"
    r"CHIP_OFFSET|CHIP_LOW_BITS|CHIP_ALIGNED|CHIP_HIGH|WINDOW_KIB)"
    r"(?![A-Za-z0-9_])"
)


def _new_identifier(match: re.Match[str]) -> str:
    """Name a constant or a macro by what its memory holds."""
    prefix = "RV_" if match[1] else ""
    return f"{prefix}{REGIONS[match[2]]}{match[3]}_{match[4]}"


def legacy(text: str) -> str:
    """Rewrite the current constants of a text to the inner ones.

    Parameters
    ----------
    text : str
        A generated package, read back to compare or to size it.

    Returns
    -------
    str
        The same text with `INSTR_BASE` as `FLASH_BASE` and so on.
    """
    for old, new in REGIONS.items():
        text = re.sub(
            rf"(?<![A-Za-z0-9_])(RV_)?{new}(\d*)_(?=[A-Z])",
            lambda m, old=old: f"{'RV32_' if m[1] else ''}{old}{m[2]}_",
            text,
        )
    return text


# Só no estado `NEW`: as palavras de comentários e mensagens, e os nomes
# das regiões e dos segmentos no script do ligador.
_WORDS = (
    (re.compile(r"\bFLASH\b \((memória de instruções)\)"), r"\1"),
    (re.compile(r"\bRAM\b \((memória de dados)\)"), r"\1"),
    (re.compile(r"\bFLASH\b(?! NOR)"), "memória de instruções"),
    (re.compile(r"\bRAM\b"), "memória de dados"),
)
_LINKER = re.compile(r"\b(rom|ram)(?=\b|_init\b)")


def _vhdl_aliases(text: str) -> str:
    """Declare the current name of each constant of a package."""
    declared = re.findall(
        r"^[ \t]*constant[ \t]+(\w+)[ \t]*:[ \t]*(\w+)", text, re.M
    )
    block = "".join(
        f"    -- Nome por função de {old}.\n"
        f"    constant {new:<22} : {kind} := {old};\n"
        for old, kind in declared
        if (new := _CONSTANT.sub(_new_identifier, old)) != old
    )
    if not block:
        return text
    return re.sub(
        r"^end package",
        lambda m: f"{block}\n{m[0]}",
        text,
        count=1,
        flags=re.M,
    )


def _macro_aliases(text: str) -> str:
    """Define the current name of each macro of a header."""
    return re.sub(
        r"^#define (RV32_(?:FLASH|RAM)\w+)([ \t].*)$",
        lambda m: (
            f"{m[0]}\n#define {_CONSTANT.sub(_new_identifier, m[1])} {m[1]}"
            if _CONSTANT.sub(_new_identifier, m[1]) != m[1]
            else m[0]
        ),
        text,
        flags=re.M,
    )


def spelled_as(text: str, state: str, suffix: str) -> str:
    """Write a generated file in the spelling of the RTL next to it.

    Parameters
    ----------
    text : str
        The file as the Tools render it, with the inner names.
    state : str
        `OLD`, `BOTH` or `NEW`.
    suffix : str
        The suffix of the file, such as `.vhd`.

    Returns
    -------
    str
        The file unchanged with `OLD`; with `BOTH`, the constants and
        macros also under their current names; with `NEW`, only the
        current names, in identifiers, comments and messages.
    """
    if state == OLD:
        return text
    if state == BOTH:
        if suffix == ".vhd":
            return _vhdl_aliases(text)
        return _macro_aliases(text) if suffix == ".h" else text
    text = _CONSTANT.sub(_new_identifier, text)
    for pattern, replacement in _WORDS:
        text = pattern.sub(replacement, text)
    if suffix == ".ld":
        return _LINKER.sub(lambda m: _SIDES[m[1]], text)
    return text
