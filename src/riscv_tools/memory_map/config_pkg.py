"""Write the `config_pkg`, the VHDL package of constants of a platform.

The package is the single mirror, in VHDL, of what the platform YAML
chooses: the base ISA (`RV64`, `RVE`), the width of the physical address
(`ADDR_BITS`), one `HAS_*` constant for each extension, cache and
peripheral that talks to the core, the memory map of the core
(BOOT_MEMORY, instruction memory and data memory, in bytes) and the
checks of the combination. The peripherals of the SoC are in the package
of the map (`riscv_tools.memory_map.generate`). It is a package of
constants, one file for each platform, because the Quartus Lite refuses
a generic package.

The unit has the name `config_pkg`, the same as the default package of
the Common-Components, so the generated file takes the place of the
default one in the list of sources (see `riscv_tools.sources`). It is
written next to the package of the map (`generate.vhdl`), which keeps
the constants that are not in it, under `generate.config_pkg`:

```yaml
generate:
  config_pkg:
    path: rtl/config_pkg.vhd
```

`riscv-tools generate-config-pkg` writes the package of a platform or
of a variant of it (`--set RV64=true --set ADDR_BITS=40`), for the
formal proof and for the matrix of profiles of the Core.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

from riscv_tools import check_names
from riscv_tools.extensions import TABLE
from riscv_tools.extensions.parameters import (
    BOOLEAN,
    assert_lines,
    check_values,
    declaration_lines,
)
from riscv_tools.extensions.table import SECTIONS
from riscv_tools.extensions.vhdl import (
    declarations,
    isa_string_lines,
    profile_asserts,
    rule_asserts,
    switch_of,
)
from riscv_tools.memory_map import chip_split
from riscv_tools.memory_map import memory as memory_choice
from riscv_tools.memory_map.chip_split import ChipWindow
from riscv_tools.memory_map.core import (
    address_bits,
    platform_dict,
    platform_list,
)
from riscv_tools.memory_map.core_profile import CORE_PARAMETERS
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.layout import DATA, INSTR
from riscv_tools.memory_map.parts import direct_window
from riscv_tools.memory_map.problems import platform_problems
from riscv_tools.memory_map.profile import (
    RV32_XLEN,
    RV64_XLEN,
    SWITCHES,
    resolve,
    with_implied,
)
from riscv_tools.memory_map.symbol_table import symbol_table

PACKAGE = "config_pkg"
# O que a `check_config` exige de cada constante que uma variante
# escreve.
_NEEDS: tuple[tuple[str, tuple[str, ...]], ...] = tuple(
    (
        switch_of(TABLE.get(name)),
        tuple(switch_of(TABLE.get(n)) for n in rule.requires),
    )
    for rule in TABLE.rules
    for name in rule.when
    # As implicações (M, Zicntr e Zihpm) o Tools liga sozinho.
    if not TABLE.get(name).implies
)
_PARAMETERS = {p.name: p for p in TABLE.parameters if not p.planned}
TEMPLATE = Path(__file__).resolve().parent / "templates" / "config_pkg.vhd.in"

_HEADER = """\
-- ============================================================================
-- Pacote de configuração da plataforma (constantes de elaboração)
--
-- Gerado por `riscv-tools` a partir de {source}.
-- Não edite à mão: mude o YAML da plataforma e gere de novo.{variant}
--
-- A unidade tem o nome do pacote padrão do Common-Components e as mesmas
-- constantes e tipos, então esta versão ocupa o lugar dele na lista de fontes.
-- ============================================================================

"""


@dataclass(frozen=True)
class BaseChoice:
    """The base ISA and the width of the address.

    Parameters
    ----------
    is_64 : bool
        The base is RV64.
    is_e : bool
        The base is E (16 registers).
    address_bits : int
        The width of the physical address.
    """

    is_64: bool
    is_e: bool
    address_bits: int


@dataclass(frozen=True)
class BusChoice:
    """How the two memories and the caches meet the bus.

    Parameters
    ----------
    instr_on_bus : bool
        The instruction memory is reached through the bus
        (`MEM_INSTR_ON_BUS`).
    data_on_bus : bool
        The data memory is reached through the bus (`MEM_DATA_ON_BUS`).
    cache_window_bits : int
        The width of the window of the tag of the caches, the same for
        `MEM_L1I_WINDOW_BITS` and `MEM_L1D_WINDOW_BITS`.
    """

    instr_on_bus: bool
    data_on_bus: bool
    cache_window_bits: int


@dataclass(frozen=True)
class MemoryChoice:
    """The sizes and the addresses of the memories.

    Parameters
    ----------
    boot_bits : int
        The exponent of the size of the BOOT_MEMORY.
    addresses : dict of {str: int}
        `INSTR_BASE`, `INSTR_END`, `DATA_BASE` and `DATA_END`, in bytes.
    windows : dict of {str: ChipWindow}
        The chip window of each region that writes `offset`.
    sizes : dict of {str: int}
        The bytes of the `FLASH` and of the `RAM`.
    """

    boot_bits: int
    addresses: dict[str, int]
    windows: dict[str, ChipWindow] = field(
        default_factory=dict[str, ChipWindow]
    )
    sizes: dict[str, int] = field(default_factory=dict[str, int])


@dataclass(frozen=True)
class Config:
    """The choices of one platform that the `config_pkg` mirrors.

    Parameters
    ----------
    base : BaseChoice
        The base ISA and the width of the address.
    flags : dict of {str: bool}
        Every `HAS_*` constant, in the order of the package: the
        extensions, the caches and the peripherals of the core.
    bus : BusChoice
        How the instruction memory, the data memory and the caches meet
        the bus.
    memory : MemoryChoice
        The sizes and the addresses of the memories.
    riscv_profile : str, optional
        The RISC-V profile the platform declares, empty without one.
    parameters : dict of {str: str}, optional
        The circuit parameters (`MUL_IMPL`, ...) a variant changes; the
        others keep the default of the table.
    """

    base: BaseChoice
    flags: dict[str, bool]
    bus: BusChoice
    memory: MemoryChoice
    riscv_profile: str = ""
    parameters: dict[str, str] = field(default_factory=dict[str, str])


def _override_value(item: str, name: str, text: str) -> bool | int | str:
    """Read the value of one `--set` pair.

    Parameters
    ----------
    item : str
        The pair as written, for the messages.
    name : str
        The constant, in upper case.
    text : str
        The value, in lower case.

    Returns
    -------
    bool, int or str
        An integer for `ADDR_BITS`, the value of a circuit parameter in
        upper case, else a boolean.

    Raises
    ------
    ValueError
        If the value is not of the type of the constant.
    """
    if name in _PARAMETERS:
        boolean = _PARAMETERS[name].type == BOOLEAN
        return text if boolean else text.upper()
    if name == "ADDR_BITS":
        if not text.isdecimal():
            raise ValueError(f"--set {item!r}: an integer is needed")
        return int(text)
    if text not in ("true", "false"):
        raise ValueError(f"--set {item!r}: true or false is needed")
    return text == "true"


def parse_overrides(items: list[str]) -> dict[str, bool | int | str]:
    """Read the `--set NAME=VALUE` pairs of a variant.

    Parameters
    ----------
    items : list of str
        The pairs: `ADDR_BITS` takes an integer, a circuit parameter one
        of its values and every other name a boolean (`true` or
        `false`).

    Returns
    -------
    dict of {str: bool, int or str}
        The value of each name.

    Raises
    ------
    ValueError
        If a pair is malformed, a value is not of the type of its name
        or the two names of a constant have different values.
    """
    written: dict[str, bool | int | str] = {}
    for item in items:
        name, sep, text = item.partition("=")
        name, text = name.strip().upper(), text.strip().lower()
        if not sep or not name:
            raise ValueError(f"--set {item!r} must be NAME=VALUE")
        written[name] = _override_value(item, name, text)
    refused = check_names.findings(" ".join(written), "--set")
    if refused:
        raise ValueError(f"--set: use {refused[0].replacement}")
    return written


def _vhdl_spec(platform: dict[str, Any]) -> dict[str, Any]:
    """Read `generate.vhdl`, which names the two memories."""
    wanted = platform_dict(platform, "generate")
    return cast(dict[str, Any], wanted.get("vhdl") or {})


def _rom_ram(platform: dict[str, Any]) -> tuple[str, str]:
    """Find the regions that are the two memories.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform: `generate.vhdl` or `config` may name them.

    Returns
    -------
    tuple of (str, str)
        The name of the instruction memory region and of the data memory
        region (`FLASH` and `RAM` by default).
    """
    spec = _vhdl_spec(platform)
    config = platform_dict(platform, "config")
    rom = spec.get("instr") or config.get("instr") or INSTR
    ram = spec.get("data") or config.get("data") or DATA
    return str(rom), str(ram)


def _flags(
    platform: dict[str, Any], generics: dict[str, bool | int]
) -> dict[str, bool]:
    """Collect the `HAS_*` constants of the extensions and the rest.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    generics : dict of {str: bool or int}
        The generics of the profile.

    Returns
    -------
    dict of {str: bool}
        The extensions of `SWITCHES`, then `MEM_L1I` and
        `MEM_L1D`. The package has no constant for a peripheral: its
        presence comes from `peripherals` and the map of the platform.
    """
    choice = memory_choice.resolve(platform)
    flags = {key.upper(): bool(generics.get(key)) for key in SWITCHES}
    flags["MEM_L1I"] = choice is not None and choice.mem_l1i
    flags["MEM_L1D"] = choice is not None and choice.mem_l1d
    return flags


def _apply(
    flags: dict[str, bool], overrides: Mapping[str, bool | int | str]
) -> dict[str, bool]:
    """Replace the flags that a variant sets.

    Parameters
    ----------
    flags : dict of {str: bool}
        The flags of the platform.
    overrides : dict of {str: bool or int}
        The variant: `RV64`, `RVE`, `ADDR_BITS` and the circuit
        parameters are read by the caller, the other names must be
        flags.

    Returns
    -------
    dict of {str: bool}
        The flags with the variant applied.

    Raises
    ------
    ValueError
        If a name is neither a flag nor one of the ones above.
    """
    own = {"RV64", "RVE", "ADDR_BITS", *_PARAMETERS}
    unknown = sorted(set(overrides) - own - set(flags))
    if unknown:
        raise ValueError(
            f"--set {', '.join(unknown)}: not a constant of the "
            "config_pkg that a variant can change"
        )
    return flags | {
        key: bool(value) for key, value in overrides.items() if key in flags
    }


def _with_implied(flags: dict[str, bool]) -> dict[str, bool]:
    """Write the package faithful to the ISA (`with_implied`)."""
    closed = with_implied({key.lower(): value for key, value in flags.items()})
    return {key: bool(closed[key.lower()]) for key in flags}


def _no_hardware(values: Mapping[str, str]) -> str:
    """Recusa no pacote um parâmetro sem hardware fora do padrão."""
    return next(
        (
            f"{row.name} has no hardware in the core yet"
            for row in TABLE.parameters
            if row.planned
            and values.get(row.name, row.default).lower()
            != row.default.lower()
        ),
        "",
    )


def _with_parameters(
    platform: dict[str, Any], overrides: Mapping[str, bool | int | str]
) -> dict[str, Any]:
    """Põe os parâmetros da variante no lugar dos da plataforma.

    Um valor de `--set` vence o de `core.parameters`, também nas
    conferências do mapa que dependem deles.
    """
    written = {
        name: str(value)
        for name, value in overrides.items()
        if name in _PARAMETERS
    }
    if not written:
        return platform
    values = dict(platform.get(CORE_PARAMETERS) or {}) | written
    return {**platform, CORE_PARAMETERS: values}


def _parameters(
    platform: dict[str, Any],
    flags: dict[str, bool],
    *,
    is_64: bool,
) -> dict[str, str]:
    """Read the parameters of a platform or variant and check them."""
    values = dict(platform.get(CORE_PARAMETERS) or {})
    switches = {key: str(value).lower() for key, value in flags.items()}
    switches["RV64"] = str(is_64).lower()
    bad = check_values(
        TABLE.parameters,
        TABLE.parameter_rules,
        switches | values,
        str(platform.get("target") or ""),
    )
    bad = bad or _no_hardware(values)
    if bad:
        raise ValueError(f"core.parameters or --set: {bad}")
    return values


def _dependency_problem(
    flags: dict[str, bool], overrides: Mapping[str, bool | int | str]
) -> str:
    """Name what a variant turns on without what it needs.

    Only the rules of a constant the variant writes are checked: the
    platform was checked when it was read, and `--profile` alone keeps
    the extras of the platform.

    Parameters
    ----------
    flags : dict of {str: bool}
        The flags, with the variant applied.
    overrides : dict of {str: bool or int}
        The variant.

    Returns
    -------
    str
        The message of the first rule broken; empty when none is.
    """
    for name, needs in _NEEDS:
        written = {name, *needs} & set(overrides)
        # Uma constante sem hardware não está em `flags`.
        if written and flags.get(name) and not all(flags[n] for n in needs):
            return f"{name} needs {' and '.join(needs)}"
    return ""


def _addresses(
    platform: dict[str, Any], table: dict[str, int]
) -> dict[str, int]:
    """Read the bases and ends of the two memories, in bytes.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    table : dict of {str: int}
        The symbols of the map.

    Returns
    -------
    dict of {str: int}
        `INSTR_BASE`, `INSTR_END`, `DATA_BASE` and `DATA_END`.
    """
    rom, ram = _rom_ram(platform)
    return {
        "INSTR_BASE": table[f"{rom}.base"],
        "INSTR_END": table[f"{rom}.end"],
        "DATA_BASE": table[f"{ram}.base"],
        "DATA_END": table[f"{ram}.end"],
    }


def _relocated(platform: dict[str, Any], bits: int) -> dict[str, Any]:
    """Give the platform another address width and move its peripherals.

    A peripheral in the upper half of the old space keeps its place
    relative to the upper half of the new one, scaled the way the
    window of sixteen slots scales: the slot (`address_bits - 4` bits
    up) is kept and the bytes inside the slot too.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    bits : int
        The width of the physical address of the variant.

    Returns
    -------
    dict of {str: Any}
        A copy with `address_bits` and the bases of the peripherals
        replaced.

    Raises
    ------
    ValueError
        If `bits` is not an integer from 1 to 64.
    """
    moved = {**platform, "address_bits": bits}
    address_bits(moved)
    old = address_bits(platform)
    old_slot_bits, slot_bits = max(old - 4, 0), max(bits - 4, 0)
    half, slot = 1 << (old - 1), 1 << old_slot_bits
    new_half = 1 << (bits - 1)
    items: list[dict[str, Any]] = []
    for periph in platform_list(platform, "peripherals"):
        base = evaluate(periph["base"])
        if base >= half:
            offset = base - half
            base = new_half + ((offset // slot) << slot_bits) + offset % slot
        items.append({**periph, "base": base})
    moved["peripherals"] = items
    return moved


def _bus_problem(flags: dict[str, bool], flash: bool, ram: bool) -> str:
    """Name the cache that a variant put over a memory off the bus.

    Parameters
    ----------
    flags : dict of {str: bool}
        The flags, with the variant applied.
    flash : bool
        The instruction memory is on the bus.
    ram : bool
        The data memory is on the bus.

    Returns
    -------
    str
        The message of the first cache that lacks its memory on the
        bus; empty when none does.
    """
    if flags["MEM_L1I"] and not flash:
        return "V-C1 MEM_L1I needs MEM_INSTR_ON_BUS"
    if flags["MEM_L1D"] and not ram:
        return "V-C2 MEM_L1D needs MEM_DATA_ON_BUS"
    return ""


def _hardware_view(
    platform: dict[str, Any], boot_bits: int, addresses: dict[str, int]
) -> tuple[int, dict[str, int]]:
    """Give the BOOT_MEMORY and INSTR_BASE that the core decodes.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    boot_bits : int
        The exponent of the BOOT_MEMORY of the map.
    addresses : dict of {str: int}
        The addresses of the map (see `_addresses`).

    Returns
    -------
    tuple of (int, dict of {str: int})
        The same two values; with the first instruction memory inside
        the core, the direct window as BOOT_MEMORY and as instruction
        memory base.
    """
    window = direct_window(platform)
    if window is None:
        return boot_bits, addresses
    return (window - 1).bit_length(), addresses | {"INSTR_BASE": window}


def _of_the_core(
    platform: dict[str, Any], generics: dict[str, bool | int]
) -> dict[str, bool | int]:
    """Liga o que o bloco `core` lista numa plataforma sem `profiles`.

    Sem a especificação dos perfis, o `resolve` só sabe a base; as
    extensões são as que o `core` escreve, as mesmas do `-march`.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    generics : dict of {str: bool or int}
        What `resolve` found.

    Returns
    -------
    dict of {str: bool or int}
        The generics, with one switch per extension of the block when
        the platform has no `profiles`.
    """
    if platform.get("profiles") is not None or "core" not in platform:
        return generics
    block = cast("dict[str, Any]", platform["core"])
    listed = {str(name).lower() for name in block["extensions"]}
    return generics | {
        e.switch: True
        for e in TABLE.extensions
        if not e.planned and e.name.lower() in listed
    }


def build_config(
    platform: dict[str, Any],
    platform_file: Path,
    overrides: Mapping[str, bool | int | str] | None = None,
) -> Config:
    """Read the choices of a platform, or of a variant of it.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    platform_file : Path
        The platform YAML, which locates the profile specification.
    overrides : dict of {str: bool or int}, optional
        The variant (see `parse_overrides`), checked as a platform of
        its own: V-A1 to V-A6 hold for its `ADDR_BITS` and `RV64`, and
        its peripherals move to the upper half of that width.

    Returns
    -------
    Config
        The choices.

    Raises
    ------
    ValueError
        If the variant names an unknown constant or the platform (with
        the variant applied) is inconsistent.
    """
    overrides = overrides or {}
    if "ADDR_BITS" in overrides:
        platform = _relocated(platform, int(overrides["ADDR_BITS"]))
    platform = _with_parameters(platform, overrides)
    base, generics, xlen = resolve(platform, platform_file)
    generics = _of_the_core(platform, generics) | {
        key: bool(overrides[key.upper()])
        for key in SWITCHES
        if key.upper() in overrides
    }
    xlen = RV64_XLEN if overrides.get("RV64", xlen == RV64_XLEN) else RV32_XLEN
    problems = platform_problems(platform, generics, xlen)
    if problems:
        raise ValueError("; ".join(str(p) for p in problems))
    table = symbol_table(platform)
    flags = _with_implied(_apply(_flags(platform, generics), overrides))
    boot = platform_list(platform, "regions")[0]["name"]
    flash, ram = memory_choice.externals(
        _vhdl_spec(platform), memory_choice.resolve(platform)
    )
    bad = _dependency_problem(flags, overrides) or _bus_problem(
        flags, bool(flash), bool(ram)
    )
    if bad:
        raise ValueError(bad)
    boot_bits, addresses = _hardware_view(
        platform,
        (table[f"{boot}.size"] - 1).bit_length(),
        _addresses(platform, table),
    )
    return _with_profile(
        Config(
            base=BaseChoice(
                is_64=xlen == RV64_XLEN,
                is_e=bool(overrides.get("RVE", base == "e")),
                address_bits=address_bits(platform, xlen),
            ),
            flags=flags,
            bus=BusChoice(
                instr_on_bus=bool(flash),
                data_on_bus=bool(ram),
                cache_window_bits=memory_choice.cache_window_bits(platform),
            ),
            memory=MemoryChoice(
                boot_bits=boot_bits,
                addresses=addresses,
                windows=chip_split.windows(platform),
                sizes=_sizes(platform, table),
            ),
            parameters=_parameters(platform, flags, is_64=xlen == RV64_XLEN),
        ),
        platform,
    )


def _address(value: int, bits: int) -> str:
    """Write a byte address as a `map_addr_st` literal.

    Parameters
    ----------
    value : int
        The address in bytes, at most `2**bits`.
    bits : int
        The width of the physical address.

    Returns
    -------
    str
        The expression: a hexadecimal literal of the digits that `bits`
        take (eight for 32 bits) or the value needs, resized to the
        `bits + 1` bits of `map_addr_st`.
    """
    digits = max((bits + 3) // 4, len(f"{value:X}"))
    return f'resize(unsigned\'(x"{value:0{digits}X}"), ADDR_BITS + 1)'


def _table_fields(values: dict[str, str]) -> dict[str, str]:
    """Gera os trechos do template que saem da tabela de extensões."""
    fields = {
        f"ext_{section}": declarations(
            TABLE,
            section,
            switch_of,
            # Sem chave em `values`, a extensão ainda não tem hardware.
            lambda row: values.get(row.switch, "false"),
            generated=True,
        )
        for section in SECTIONS
    }
    fields["isa_string"] = isa_string_lines(TABLE, switch_of)
    fields["isa_rules"] = rule_asserts(TABLE, switch_of, generated=True)
    return fields


def _profile_fields(name: str) -> dict[str, str]:
    """Os trechos do perfil RISC-V, vazios quando não há um."""
    if not name:
        return {"isa_profile": "", "profile_rules": ""}
    rules = profile_asserts(TABLE, switch_of, "RV64", "RVE")
    return {
        "isa_profile": (
            "\n    -- Perfil RISC-V que a configuração cumpre.\n"
            f'    constant ISA_PROFILE : string := "{name}";'
        ),
        "profile_rules": f"\n{rules}",
    }


def _with_profile(config: Config, platform: dict[str, Any]) -> Config:
    """Confere o perfil RISC-V declarado contra a configuração final."""
    name = str(platform.get("riscv_profile") or "")
    if not name:
        return config
    enabled = {
        e.name for e in TABLE.extensions if config.flags.get(e.switch.upper())
    }
    checked = TABLE.check_riscv_profile(
        name,
        64 if config.base.is_64 else 32,
        "E" if config.base.is_e else "I",
        enabled,
        config.parameters,
    )
    return replace(config, riscv_profile=checked)


def render_config_pkg(
    config: Config,
    source: str,
    overrides: Mapping[str, bool | int | str] | None = None,
) -> str:
    """Render the `config_pkg` of a platform.

    Parameters
    ----------
    config : Config
        The choices (see `build_config`).
    source : str
        The platform file, for the header.
    overrides : dict of {str: bool or int}, optional
        The variant, named in the header.

    Returns
    -------
    str
        The file: the header, then the text of the package of the
        Common-Components with the values of the platform.
    """
    variant = "".join(
        f"\n-- Variante: {key}={str(value).lower()}."
        for key, value in (overrides or {}).items()
    )
    bits = config.base.address_bits
    fields: dict[str, str] = {
        key.lower(): str(value).lower() for key, value in config.flags.items()
    }
    fields |= {
        "is_64": str(config.base.is_64).lower(),
        "is_e": str(config.base.is_e).lower(),
        "addr_bits": str(bits),
        "boot_memory_bits": str(config.memory.boot_bits),
        "i_cache_window_bits": str(config.bus.cache_window_bits),
        "d_cache_window_bits": str(config.bus.cache_window_bits),
        "instr_on_bus": str(config.bus.instr_on_bus).lower(),
        "data_on_bus": str(config.bus.data_on_bus).lower(),
    }
    fields |= _chip_fields(config)
    fields |= {
        key.lower(): _address(value, bits)
        for key, value in config.memory.addresses.items()
    }
    body = TEMPLATE.read_text(encoding="utf-8").format(
        **fields,
        **_table_fields(fields),
        **_profile_fields(config.riscv_profile),
        parameters=declaration_lines(TABLE.parameters, config.parameters),
        parameter_rules=assert_lines(TABLE.parameters, TABLE.parameter_rules),
    )
    return _HEADER.format(source=source, variant=variant) + body


def source_name(platform_file: Path, root: Path) -> str:
    """Name the platform file for the header of a generated file.

    Parameters
    ----------
    platform_file : Path
        The platform YAML.
    root : Path
        The project root.

    Returns
    -------
    str
        The path relative to the root, or the file name when the
        platform is outside it.
    """
    try:
        return str(platform_file.relative_to(root))
    except ValueError:
        return platform_file.name


def render_variant(
    platform: dict[str, Any],
    platform_file: Path,
    root: Path,
    overrides: Mapping[str, bool | int | str] | None = None,
) -> str:
    """Render the `config_pkg` of a platform or of a variant of it.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    platform_file : Path
        The platform YAML.
    root : Path
        The project root, for the header.
    overrides : dict of {str: bool or int}, optional
        The variant (see `parse_overrides`).

    Returns
    -------
    str
        The file.

    Raises
    ------
    ValueError
        If the platform or the variant is inconsistent.
    """
    config = build_config(platform, platform_file, overrides)
    return render_config_pkg(
        config,
        source_name(platform_file, root),
        overrides,
    )


def _sizes(platform: dict[str, Any], table: dict[str, int]) -> dict[str, int]:
    """Read the bytes of the instruction memory and of the data memory.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    table : dict of {str: int}
        The symbols of the map.

    Returns
    -------
    dict of {str: int}
        `FLASH` and `RAM`.
    """
    rom, ram = _rom_ram(platform)
    return {INSTR: table[f"{rom}.size"], DATA: table[f"{ram}.size"]}


_MEMORY_WORDS = {"INSTR": "memória de instruções", "DATA": "memória de dados"}


def _chip_lines(prefix: str, window: ChipWindow | None) -> str:
    """Write the VHDL constants of the place of a region in its chip.

    Parameters
    ----------
    prefix : str
        `INSTR` or `DATA`.
    window : ChipWindow or None
        The window; None when the platform gives no `offset`.

    Returns
    -------
    str
        Four constants, each with its comment, after a line break each;
        empty without a window.
    """
    if window is None:
        return ""
    memory = _MEMORY_WORDS[prefix]
    rows = (
        (
            f"Byte do chip onde a {memory} começa (0 sem `offset`).",
            "CHIP_OFFSET",
            "natural",
            str(window.offset),
        ),
        (
            f"Bits baixos do endereço do SoC que percorrem a {memory}.",
            "CHIP_LOW_BITS",
            "natural",
            str(window.low_bits),
        ),
        (
            f"A {memory} usa uma constante nos bits altos, sem somador.",
            "CHIP_ALIGNED",
            "boolean",
            str(window.aligned).lower(),
        ),
        (
            f"Constante dos bits altos da {memory} (vale com CHIP_ALIGNED).",
            "CHIP_HIGH",
            "natural",
            str(window.fixed_high),
        ),
    )
    return "\n" + "\n".join(
        f"    -- {comment}\n"
        f"    constant {prefix}_{name:<13} : {kind:<8} := {value};"
        for comment, name, kind, value in rows
    )


def _flash_window(config: Config) -> str:
    """Write the constant of the instruction window, in KiB.

    Parameters
    ----------
    config : Config
        The choices.

    Returns
    -------
    str
        `INSTR_WINDOW_KIB` with its comment, which the region router
        takes as its window; empty when the platform declares no
        `offset`, so the package stays the default one.
    """
    if not config.memory.windows:
        return ""
    kib = -(-config.memory.sizes.get(INSTR, 0) // 1024)
    return (
        "\n    -- Janela da memória de instruções que o roteador de regiões "
        "cobre, em KiB "
        "(o tamanho da região).\n"
        f"    constant INSTR_WINDOW_KIB    : natural    := {kib};"
    )


def _chip_fields(config: Config) -> dict[str, str]:
    """Write the fields of the template that carry the chip windows.

    Parameters
    ----------
    config : Config
        The choices.

    Returns
    -------
    dict of {str: str}
        `flash_chip` and `ram_chip`, empty without an `offset`.
    """
    return {
        "flash_chip": _flash_window(config)
        + _chip_lines("INSTR", config.memory.windows.get(INSTR)),
        "ram_chip": _chip_lines("DATA", config.memory.windows.get(DATA)),
    }
