"""Escreve o `config_pkg`, o pacote VHDL de constantes da plataforma.

O pacote é o único espelho, em VHDL, do que o YAML da plataforma escolhe:
a ISA base (`RV64`, `RVE`), a largura do endereço físico (`ADDR_BITS`),
uma constante `HAS_*` para cada extensão, cache e periférico que fala com
o núcleo, o mapa de memória do núcleo (BOOT_MEMORY, memória de instruções
e memória de dados, em bytes) e as checagens da combinação. Os
periféricos do SoC estão no pacote do mapa
(`riscv_tools.memory_map.generate`). É um pacote de constantes, um
arquivo por plataforma, porque o Quartus Lite recusa um pacote genérico.

A unidade tem o nome `config_pkg`, o mesmo do pacote padrão do
Common-Components, então o arquivo gerado ocupa o lugar do padrão na
lista de fontes (veja `riscv_tools.sources`). Ele é escrito ao lado do
pacote do mapa (`generate.vhdl`), que guarda as constantes que não estão
nele, em `generate.config_pkg`:

```yaml
generate:
  config_pkg:
    path: rtl/config_pkg.vhd
```

`riscv-tools generate-config-pkg` escreve o pacote de uma plataforma ou
de uma variante dela (`--set RV64=true --set ADDR_BITS=40`), para a prova
formal e para a matriz de perfis do Core.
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
    """A ISA base e a largura do endereço.

    Parameters
    ----------
    is_64 : bool
        A base é RV64.
    is_e : bool
        A base é E (16 registradores).
    address_bits : int
        A largura do endereço físico.
    """

    is_64: bool
    is_e: bool
    address_bits: int


@dataclass(frozen=True)
class BusChoice:
    """Como as duas memórias e as caches se ligam ao barramento.

    Parameters
    ----------
    instr_on_bus : bool
        A memória de instruções é alcançada pelo barramento
        (`MEM_INSTR_ON_BUS`).
    data_on_bus : bool
        A memória de dados é alcançada pelo barramento
        (`MEM_DATA_ON_BUS`).
    cache_window_bits : int
        A largura da janela da tag das caches, a mesma para
        `MEM_L1I_WINDOW_BITS` e `MEM_L1D_WINDOW_BITS`.
    """

    instr_on_bus: bool
    data_on_bus: bool
    cache_window_bits: int


@dataclass(frozen=True)
class MemoryChoice:
    """Os tamanhos e os endereços das memórias.

    Parameters
    ----------
    boot_bits : int
        O expoente do tamanho da BOOT_MEMORY.
    addresses : dict of {str: int}
        `INSTR_BASE`, `INSTR_END`, `DATA_BASE` e `DATA_END`, em bytes.
    windows : dict of {str: ChipWindow}
        A janela no chip de cada região que escreve `offset`.
    sizes : dict of {str: int}
        Os bytes de `INSTR` e de `DATA`.
    """

    boot_bits: int
    addresses: dict[str, int]
    windows: dict[str, ChipWindow] = field(
        default_factory=dict[str, ChipWindow]
    )
    sizes: dict[str, int] = field(default_factory=dict[str, int])


@dataclass(frozen=True)
class Config:
    """As escolhas de uma plataforma que o `config_pkg` espelha.

    Parameters
    ----------
    base : BaseChoice
        A ISA base e a largura do endereço.
    flags : dict of {str: bool}
        Toda constante `HAS_*`, na ordem do pacote, com as extensões, as
        caches e os periféricos do núcleo.
    bus : BusChoice
        Como a memória de instruções, a memória de dados e as caches se
        ligam ao barramento.
    memory : MemoryChoice
        Os tamanhos e os endereços das memórias.
    riscv_profile : str, optional
        O perfil RISC-V que a plataforma declara, vazio sem um.
    parameters : dict of {str: str}, optional
        Os parâmetros de circuito (`MUL_IMPL`, ...) que uma variante
        muda; os demais mantêm o padrão da tabela.
    """

    base: BaseChoice
    flags: dict[str, bool]
    bus: BusChoice
    memory: MemoryChoice
    riscv_profile: str = ""
    parameters: dict[str, str] = field(default_factory=dict[str, str])


def _override_value(item: str, name: str, text: str) -> bool | int | str:
    """Lê o valor de um par de `--set`.

    Parameters
    ----------
    item : str
        O par como escrito, para as mensagens.
    name : str
        A constante, em maiúsculas.
    text : str
        O valor, em minúsculas.

    Returns
    -------
    bool, int or str
        Um inteiro para `ADDR_BITS`, o valor de um parâmetro de circuito
        em maiúsculas, senão um booleano.

    Raises
    ------
    ValueError
        Se o valor não for do tipo da constante.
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
    """Lê os pares `--set NAME=VALUE` de uma variante.

    Parameters
    ----------
    items : list of str
        Os pares, em que `ADDR_BITS` recebe um inteiro, um parâmetro de
        circuito um dos seus valores e todo outro nome um booleano
        (`true` ou `false`).

    Returns
    -------
    dict of {str: bool, int or str}
        O valor de cada nome.

    Raises
    ------
    ValueError
        Se um par for malformado, um valor não for do tipo do seu nome
        ou os dois nomes de uma constante tiverem valores diferentes.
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
    """Lê `generate.vhdl`, que nomeia as duas memórias."""
    wanted = platform_dict(platform, "generate")
    return cast(dict[str, Any], wanted.get("vhdl") or {})


def _rom_ram(platform: dict[str, Any]) -> tuple[str, str]:
    """Acha as regiões que são as duas memórias.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, em que `generate.vhdl` ou `config` podem
        nomeá-las.

    Returns
    -------
    tuple of (str, str)
        O nome da região da memória de instruções e o da região da
        memória de dados (`INSTR` e `DATA` por padrão).
    """
    spec = _vhdl_spec(platform)
    config = platform_dict(platform, "config")
    rom = spec.get("instr") or config.get("instr") or INSTR
    ram = spec.get("data") or config.get("data") or DATA
    return str(rom), str(ram)


def _flags(
    platform: dict[str, Any], generics: dict[str, bool | int]
) -> dict[str, bool]:
    """Coleta as constantes `HAS_*` das extensões e do resto.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    generics : dict of {str: bool or int}
        Os genéricos do perfil.

    Returns
    -------
    dict of {str: bool}
        As extensões de `SWITCHES`, depois `MEM_L1I` e `MEM_L1D`. O
        pacote não tem constante para um periférico, porque a presença
        dele vem de `peripherals` e do mapa da plataforma.
    """
    choice = memory_choice.resolve(platform)
    flags = {key.upper(): bool(generics.get(key)) for key in SWITCHES}
    flags["MEM_L1I"] = choice is not None and choice.mem_l1i
    flags["MEM_L1D"] = choice is not None and choice.mem_l1d
    return flags


def _apply(
    flags: dict[str, bool], overrides: Mapping[str, bool | int | str]
) -> dict[str, bool]:
    """Substitui as flags que uma variante define.

    Parameters
    ----------
    flags : dict of {str: bool}
        As flags da plataforma.
    overrides : dict of {str: bool or int}
        A variante, em que `RV64`, `RVE`, `ADDR_BITS` e os parâmetros de
        circuito são lidos por quem chama, e os demais nomes precisam
        ser flags.

    Returns
    -------
    dict of {str: bool}
        As flags com a variante aplicada.

    Raises
    ------
    ValueError
        Se um nome não for uma flag nem um dos de cima.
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
    """Escreve o pacote fiel à ISA (`with_implied`)."""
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
    """Lê os parâmetros de uma plataforma ou variante e os confere."""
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
    """Nomeia o que uma variante liga sem o que ele precisa.

    Só as regras de uma constante que a variante escreve são conferidas,
    porque a plataforma já foi conferida ao ser lida, e o `--profile`
    sozinho mantém os extras da plataforma.

    Parameters
    ----------
    flags : dict of {str: bool}
        As flags, com a variante aplicada.
    overrides : dict of {str: bool or int}
        A variante.

    Returns
    -------
    str
        A mensagem da primeira regra quebrada; vazia quando nenhuma é.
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
    """Lê as bases e os fins das duas memórias, em bytes.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    dict of {str: int}
        `INSTR_BASE`, `INSTR_END`, `DATA_BASE` e `DATA_END`.
    """
    rom, ram = _rom_ram(platform)
    return {
        "INSTR_BASE": table[f"{rom}.base"],
        "INSTR_END": table[f"{rom}.end"],
        "DATA_BASE": table[f"{ram}.base"],
        "DATA_END": table[f"{ram}.end"],
    }


def _relocated(platform: dict[str, Any], bits: int) -> dict[str, Any]:
    """Dá outra largura de endereço à plataforma e move os periféricos.

    Um periférico na metade superior do espaço antigo mantém o lugar em
    relação à metade superior do novo, escalado como a janela de
    dezesseis slots escala, ou seja, o slot (`address_bits - 4` bits
    acima) é mantido e os bytes dentro do slot também.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    bits : int
        A largura do endereço físico da variante.

    Returns
    -------
    dict of {str: Any}
        Uma cópia com `address_bits` e as bases dos periféricos
        substituídos.

    Raises
    ------
    ValueError
        Se `bits` não for um inteiro de 1 a 64.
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
    """Nomeia a cache que uma variante pôs sobre memória fora do bus.

    Parameters
    ----------
    flags : dict of {str: bool}
        As flags, com a variante aplicada.
    flash : bool
        A memória de instruções está no barramento.
    ram : bool
        A memória de dados está no barramento.

    Returns
    -------
    str
        A mensagem da primeira cache a que falta a memória no
        barramento; vazia quando nenhuma é.
    """
    if flags["MEM_L1I"] and not flash:
        return "V-C1 MEM_L1I needs MEM_INSTR_ON_BUS"
    if flags["MEM_L1D"] and not ram:
        return "V-C2 MEM_L1D needs MEM_DATA_ON_BUS"
    return ""


def _hardware_view(
    platform: dict[str, Any], boot_bits: int, addresses: dict[str, int]
) -> tuple[int, dict[str, int]]:
    """Dá a BOOT_MEMORY e o INSTR_BASE que o núcleo decodifica.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    boot_bits : int
        O expoente da BOOT_MEMORY do mapa.
    addresses : dict of {str: int}
        Os endereços do mapa (veja `_addresses`).

    Returns
    -------
    tuple of (int, dict of {str: int})
        Os mesmos dois valores; com a primeira memória de instruções
        dentro do núcleo, a janela direta como BOOT_MEMORY e como base
        da memória de instruções.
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
        A plataforma carregada.
    generics : dict of {str: bool or int}
        O que o `resolve` achou.

    Returns
    -------
    dict of {str: bool or int}
        Os genéricos, com uma chave por extensão do bloco quando a
        plataforma não tem `profiles`.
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
    """Lê as escolhas de uma plataforma ou de uma variante dela.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    platform_file : Path
        O YAML da plataforma, que localiza a especificação do perfil.
    overrides : dict of {str: bool or int}, optional
        A variante (veja `parse_overrides`), conferida como uma
        plataforma própria, com o V-A1 ao V-A6 valendo para o seu
        `ADDR_BITS` e `RV64`, e os periféricos dela indo para a metade
        superior dessa largura.

    Returns
    -------
    Config
        As escolhas.

    Raises
    ------
    ValueError
        Se a variante nomear uma constante desconhecida ou a plataforma
        (com a variante aplicada) for inconsistente.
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
    """Escreve um endereço de byte como um literal `map_addr_st`.

    Parameters
    ----------
    value : int
        O endereço em bytes, no máximo `2**bits`.
    bits : int
        A largura do endereço físico.

    Returns
    -------
    str
        A expressão, um literal hexadecimal com os dígitos que `bits`
        ocupam (oito para 32 bits) ou que o valor precisa,
        redimensionado para os `bits + 1` bits de `map_addr_st`.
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
    """Gera o `config_pkg` de uma plataforma.

    Parameters
    ----------
    config : Config
        As escolhas (veja `build_config`).
    source : str
        O arquivo da plataforma, para o cabeçalho.
    overrides : dict of {str: bool or int}, optional
        A variante, nomeada no cabeçalho.

    Returns
    -------
    str
        O arquivo, com o cabeçalho e depois o texto do pacote do
        Common-Components com os valores da plataforma.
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
    """Nomeia o arquivo da plataforma no cabeçalho de um arquivo gerado.

    Parameters
    ----------
    platform_file : Path
        O YAML da plataforma.
    root : Path
        A raiz do projeto.

    Returns
    -------
    str
        O caminho relativo à raiz, ou o nome do arquivo quando a
        plataforma está fora dela.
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
    """Gera o `config_pkg` de uma plataforma ou de uma variante dela.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    platform_file : Path
        O YAML da plataforma.
    root : Path
        A raiz do projeto, para o cabeçalho.
    overrides : dict of {str: bool or int}, optional
        A variante (veja `parse_overrides`).

    Returns
    -------
    str
        O arquivo.

    Raises
    ------
    ValueError
        Se a plataforma ou a variante for inconsistente.
    """
    config = build_config(platform, platform_file, overrides)
    return render_config_pkg(
        config,
        source_name(platform_file, root),
        overrides,
    )


def _sizes(platform: dict[str, Any], table: dict[str, int]) -> dict[str, int]:
    """Lê os bytes da memória de instruções e da memória de dados.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    dict of {str: int}
        `INSTR` e `DATA`.
    """
    rom, ram = _rom_ram(platform)
    return {INSTR: table[f"{rom}.size"], DATA: table[f"{ram}.size"]}


_MEMORY_WORDS = {"INSTR": "memória de instruções", "DATA": "memória de dados"}


def _chip_lines(prefix: str, window: ChipWindow | None) -> str:
    """Escreve as constantes VHDL do lugar de uma região no chip.

    Parameters
    ----------
    prefix : str
        `INSTR` ou `DATA`.
    window : ChipWindow or None
        A janela; None quando a plataforma não dá `offset`.

    Returns
    -------
    str
        Quatro constantes, cada uma com o comentário, cada uma depois de
        uma quebra de linha; vazio sem janela.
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
    """Escreve a constante da janela de instruções, em KiB.

    Parameters
    ----------
    config : Config
        As escolhas.

    Returns
    -------
    str
        `INSTR_WINDOW_KIB` com o comentário, que o roteador de regiões
        toma como janela; vazio quando a plataforma não declara
        `offset`, para o pacote continuar o padrão.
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
    """Escreve os campos do template que levam as janelas do chip.

    Parameters
    ----------
    config : Config
        As escolhas.

    Returns
    -------
    dict of {str: str}
        `flash_chip` e `ram_chip`, vazios sem um `offset`.
    """
    return {
        "flash_chip": _flash_window(config)
        + _chip_lines("INSTR", config.memory.windows.get(INSTR)),
        "ram_chip": _chip_lines("DATA", config.memory.windows.get(DATA)),
    }
