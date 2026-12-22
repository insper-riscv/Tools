"""A seção `memory` de uma config de projeto, lida do mapa.

Uma config de projeto nomeia o arquivo da plataforma com
`memory_map: <path>`. A seção `config` da plataforma diz quais regiões
são a memória de instruções e a memória de dados e quais memórias de
simulação tiram do mapa a largura do endereço:

```yaml
config:
  instr: INSTR
  data: DATA
  addr_widths: [boot_memory, instr, data]
```

A ISA base do `profile` da plataforma (`i` ou `e`) vira `isa.base`, que
escolhe o `-march` e o `-mabi` dos programas e da memória de boot. Uma
plataforma com `address_bits` diferente de 32 também dá
`memory.addr_bits`, e uma com perfil `rv64` dá `isa.xlen`. Uma
plataforma cujas regiões de SDRAM não começam no byte 0 do chip também
dá `memory.sdram_windows`. Uma memória de instruções cujo armazenamento
não começa no endereço 0 (veja `flash_storage`) dá
`memory.instr_origin` e o genérico `INSTR_STORAGE_ORIGIN_KIB`, e uma
cuja memória de dados fica em lógica (`storage: lut`) dá
`memory.data_storage`.

Os valores saem como as chaves de `memory` que as ferramentas leem
(`boot_memory_base`, `boot_memory_words`, `instr_base`, `instr_words`,
`data_base`, `data_words`, `tohost_addr` e `fromhost_addr`), como o
ambiente `TOHOST_ADDR` e `STDOUT_ADDR` da simulação e como os
`sim.parameters.*_addr_width`, então nenhum endereço ou tamanho é
digitado duas vezes. Com uma seção `memory` (veja `memory`) os
parâmetros também levam a escolha de memórias e caches, e `addr_widths`
pode ser omitido, caso em que lista a memória de boot e cada memória
interna.
"""

from pathlib import Path
from typing import Any, cast

from riscv_tools.config_package.config_pkg import render_variant
from riscv_tools.core_map.profile import resolve
from riscv_tools.interrupt_map.irq_lines import listed_lines
from riscv_tools.mapping_access import subdict
from riscv_tools.memory_choice import chip_split
from riscv_tools.memory_choice import memory as memory_choice
from riscv_tools.memory_choice.banks import bank_list
from riscv_tools.memory_map import host_map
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
from riscv_tools.memory_map.parts import data_parts, parts
from riscv_tools.memory_map.storage import DATA, LUT, lut_memories
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides

DEFAULT_XLEN = 32


def _width(words: int) -> str:
    """Conta os bits de endereço de uma memória de `words` palavras.

    Parameters
    ----------
    words : int
        A profundidade da memória.

    Returns
    -------
    str
        Os bits do endereço de palavra, como a string do genérico.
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
    """Lê do mapa as chaves `memory` da config.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, cuja seção `config` nomeia a memória de
        instruções e a memória de dados.
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    dict of {str: int}
        As bases e as palavras das memórias, e `tohost_addr`,
        `fromhost_addr` e `launch_addr` quando o mapa os reserva.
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
    """Lê do mapa os genéricos do topo de simulação.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, cujo `config.addr_widths` lista as
        memórias.
    memory : dict of {str: int}
        As chaves de `memory` (veja `_memory`).

    Returns
    -------
    dict of {str: str or bool}
        As larguras de endereço e os genéricos das memórias e caches
        (veja `memory.parameters`), e a linha do PLIC de cada fonte que
        a plataforma lista (veja `irq_lines`), que o runner passa só a
        um topo que a declara. A base e as extensões não são genéricos
        do topo, elas chegam ao núcleo pelo `config_pkg`. Vazio para uma
        plataforma ASIC, cujo topo tira todo tamanho do pacote do mapa.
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
    """Gera o `config_pkg` do perfil para a simulação.

    A base e as extensões do núcleo são constantes do `config_pkg`, não
    genéricos do topo, então a simulação de um perfil diferente do da
    própria plataforma (`--profile`) compila este texto no lugar do
    arquivo da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    platform_file : Path
        O YAML da plataforma, nomeado no cabeçalho do pacote.

    Returns
    -------
    str
        O pacote, ou uma string vazia quando a plataforma não pede
        `generate.config_pkg`.
    """
    if "config_pkg" not in platform_dict(platform, "generate"):
        return ""
    return render_variant(platform, platform_file, platform_file.parent)


def _sdram_windows(
    platform: dict[str, Any],
) -> dict[str, dict[str, int]]:
    """Dá o `memory.sdram_windows` de um chip de SDRAM dividido.

    Sem a chave o hospedeiro toma a memória de dados a partir do
    primeiro byte do chip, então a tabela só é escrita quando uma região
    começa em outro lugar.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: dict of {str: int}}
        `base`, `size` e `offset` de cada região que escreve um
        `offset`; vazio quando todas estão no byte 0 do chip.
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


def _with_windows(memory: dict[str, Any], windows: Any) -> dict[str, Any]:
    """Junta as janelas da SDRAM à seção `memory`, quando há."""
    return {**memory, "sdram_windows": windows} if windows else memory


def config_from_platform(
    platform_file: Path, overrides: RunOverrides = NO_OVERRIDES
) -> dict[str, Any]:
    """Monta as chaves da config que o mapa da plataforma fixa.

    Parameters
    ----------
    platform_file : Path
        O YAML da plataforma.
    overrides : RunOverrides, optional
        As opções globais da linha de comando.

    Returns
    -------
    dict of {str: Any}
        Uma config parcial com `isa`, `memory` (com `sdram_windows`
        quando a plataforma divide o chip de SDRAM) e `sim` (o `env` das
        palavras do hospedeiro e os `parameters` do topo de simulação).
    """
    platform = load_platform(platform_file, overrides)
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
    config: dict[str, Any] = {
        "memory": _with_windows(memory, _sdram_windows(platform)),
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
    """Acha o arquivo specs de um banco em `generate.bank_specs`.

    Parameters
    ----------
    generate : dict of {str: Any}
        A seção `generate` da plataforma.
    bank : str
        O banco para o qual os programas de teste são ligados (`A` ou
        `B`).

    Returns
    -------
    str or None
        O caminho da entrada cujo `instr` é `BANK_<bank>_PAYLOAD`, ou
        None quando a plataforma não tem essa entrada.
    """
    wanted = f"BANK_{bank.upper()}_PAYLOAD"
    entries = cast("list[dict[str, Any]]", generate.get("bank_specs") or [])
    for entry in entries:
        if str(entry.get("instr", "")) == wanted:
            return str(entry["path"])
    return None


def paths_from_platform(
    platform_file: Path,
    bank: str | None,
    overrides: RunOverrides = NO_OVERRIDES,
) -> dict[str, Any]:
    """Dá os caminhos da config que a plataforma já nomeia.

    A seção `generate` escreve o arquivo specs do ligador e o script de
    ligação da memória de boot, então a config não precisa repetir os
    caminhos deles. O que a própria config escreve ainda vale, já que
    estas chaves são só padrões.

    Parameters
    ----------
    platform_file : Path
        O YAML da plataforma.
    bank : str or None
        O banco de `flash_image.bank` quando os programas são
        empacotados como uma imagem da memória de instruções; o arquivo
        specs deles é o daquele banco.
    overrides : RunOverrides, optional
        As opções globais da linha de comando.

    Returns
    -------
    dict of {str: Any}
        Uma config parcial com `toolchain.specs` e
        `paths.boot_memory_linker_script`, sem o que a plataforma não
        gera.
    """
    generate = platform_dict(
        load_platform(platform_file, overrides), "generate"
    )
    plain = subdict(generate, "specs")
    boot_ld = subdict(generate, "boot_ld")
    specs = _bank_specs(generate, bank) if bank else plain.get("path")
    linker = boot_ld.get("path")
    found: dict[str, Any] = {}
    if specs:
        found["toolchain"] = {"specs": str(specs)}
    if linker:
        found["paths"] = {"boot_memory_linker_script": str(linker)}
    return found
