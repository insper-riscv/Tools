"""A seção `memory` de uma plataforma, com memórias e caches.

A plataforma escolhe quatro coisas independentes, que são se a memória de
instruções e a memória de dados ficam fora do chip e se existem uma cache
de instruções (`icache`, a $I) e uma cache de dados (`dcache`, a $D).
Nove das dezesseis combinações são válidas, porque a cache de instruções
precisa da memória de instruções no barramento e a cache de dados precisa
da memória de dados no barramento.

```yaml
memory:
  instr:  {external: true}
  data:   {external: true}
  icache: {enabled: true, size_bits: 4096}
  dcache: {enabled: true, size_bits: 4096}
```

Nada tem padrão, e um campo ausente é um erro, então uma plataforma nunca
constrói uma combinação diferente da que o autor escreveu. `size_bits` só
é necessário quando a cache está habilitada.

O `--memory` da linha de comando substitui campos da seção em uma
execução, para que uma matriz de testes rode a mesma plataforma nas
dezesseis combinações. A sintaxe é uma lista separada por vírgulas de
`chave=valor`:

| Chave | Valores |
| :--- | :--- |
| `instr`, `data` | `int` ou `ext` |
| `icache`, `dcache` | `on`, `off` ou um tamanho em bits (liga a cache) |

Uma chave não nomeada mantém a escolha da plataforma. Uma plataforma sem
seção `memory` precisa das quatro chaves. `on` sem tamanho usa o
`size_bits` da plataforma, ou 4096 quando ela não tem um.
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
# Os dispositivos de memória de instruções que o núcleo não consegue
# apagar nem programar.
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
# Onde cada escolha é escrita no bloco `memory` de uma plataforma.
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
    """As memórias e caches que uma plataforma escolheu.

    Parameters
    ----------
    instr_external : bool
        A memória de instruções fica fora do chip.
    data_external : bool
        A memória de dados fica fora do chip.
    mem_l1i : bool
        A cache de instruções existe.
    mem_l1d : bool
        A cache de dados existe.
    mem_l1i_size_bits : int
        O tamanho da cache de instruções em bits (256 sem ela).
    mem_l1d_size_bits : int
        O tamanho da cache de dados em bits (256 sem ela).
    mem_l1d_write_buffer : int
        As palavras do write buffer da cache de dados (0 sem ele).
    """

    instr_external: bool
    data_external: bool
    mem_l1i: bool
    mem_l1d: bool
    mem_l1i_size_bits: int
    mem_l1d_size_bits: int
    mem_l1d_write_buffer: int = 0


def _entry(key: str, value: str) -> dict[str, Any]:
    """Transforma um `chave=valor` de `--memory` em entrada da seção.

    Parameters
    ----------
    key : str
        `instr`, `data`, `icache` ou `dcache`.
    value : str
        O que vem depois do `=`.

    Returns
    -------
    dict of {str: Any}
        Os campos a mesclar na entrada da seção.

    Raises
    ------
    ValueError
        Se a chave ou o valor não for válido.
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
    """Lê o valor de `--memory`.

    Parameters
    ----------
    text : str
        Uma lista por vírgulas, como
        `instr=ext,data=int,icache=on,dcache=off`.

    Returns
    -------
    dict of {str: dict of {str: Any}}
        As entradas da seção que o texto nomeia.

    Raises
    ------
    ValueError
        Se um par for malformado, repetido ou tiver uma chave ou um
        valor desconhecido.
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
    """Substitui campos do `memory` das plataformas lidas a partir daqui.

    Parameters
    ----------
    text : str or None
        O valor de `--memory`, ou None para seguir cada plataforma.

    Raises
    ------
    ValueError
        Se o texto não for válido (veja `parse_override`).
    """
    _override[0] = None if text is None else parse_override(text)


def _merged(platform: dict[str, Any]) -> Any:
    """Aplica a substituição sobre a seção `memory` da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    Any
        A seção como a plataforma a escreveu quando não há
        substituição, None quando nenhuma das duas existe, senão o
        mapeamento mesclado.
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
    """Diz se a plataforma (ou a linha de comando) tem um `memory`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    bool
        True quando há uma seção `memory` a ler.
    """
    return _merged(platform) is not None


def _problem(detail: str) -> Mismatch:
    """Embrulha uma mensagem como problema da escolha de memória.

    Parameters
    ----------
    detail : str
        O que está errado.

    Returns
    -------
    Mismatch
        O problema.
    """
    return Mismatch("memory", "", detail)


def _flag(
    raw: dict[str, Any], key: str, field: str, found: list[Mismatch]
) -> bool:
    """Lê um campo booleano da seção.

    Parameters
    ----------
    raw : dict of {str: Any}
        A seção mesclada.
    key : str
        `instr`, `data`, `icache` ou `dcache`.
    field : str
        `external` ou `enabled`.
    found : list of Mismatch
        Onde um campo ausente ou malformado é relatado.

    Returns
    -------
    bool
        O valor; False quando não é válido.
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
    """Lê o tamanho de uma cache.

    Parameters
    ----------
    raw : dict of {str: Any}
        A seção mesclada.
    key : str
        `icache` ou `dcache`.
    enabled : bool
        Se a cache existe.
    found : list of Mismatch
        Onde um tamanho ausente ou inválido é relatado.

    Returns
    -------
    int
        O `size_bits` de uma cache habilitada, senão o mínimo.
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
    """Lê o write buffer da cache de dados.

    Parameters
    ----------
    raw : dict of {str: Any}
        A seção mesclada.
    found : list of Mismatch
        Onde uma profundidade inválida é relatada.

    Returns
    -------
    int
        O `write_buffer` da cache de dados, 0 quando omitido.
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
    """Acha chaves da seção que nenhuma combinação usa.

    Parameters
    ----------
    raw : dict of {str: Any}
        A seção mesclada.

    Returns
    -------
    list of Mismatch
        Um por chave desconhecida.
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
    """Lê a escolha de memória e confere que é bem formada.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    tuple of (Memory or None, list of Mismatch)
        A escolha (None quando a plataforma e a linha de comando a
        deixam de fora) e os problemas dos campos dela.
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
    """Lê a escolha de memória, que precisa ser bem formada.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    Memory or None
        A escolha; None quando a plataforma a deixa de fora.

    Raises
    ------
    ValueError
        Se um campo faltar ou for inválido.
    """
    memory, found = read(platform)
    if found:
        raise ValueError("; ".join(str(p) for p in found))
    return memory


def region_span(
    platform: dict[str, Any], key: str
) -> tuple[str, int, int] | None:
    """Acha a região que a plataforma nomeia como uma das memórias.

    As regiões padrão, `INSTR` e `DATA`, são os envelopes dos segmentos
    de `memory.instructions` e `memory.data` (veja
    `riscv_tools.memory_map.segments`).

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, em que `config` ou `generate.vhdl`
        nomeia as regiões em `instr` e `data`.
    key : str
        `instr` ou `data`.

    Returns
    -------
    tuple of (str, int, int) or None
        O nome, a base e o tamanho da região; None quando a plataforma
        não a nomeia.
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
    """Diz se toda região fica dentro de uma janela alinhada.

    Parameters
    ----------
    regions : list of tuple of (str, int, int)
        O nome, a base e o tamanho das regiões.
    bits : int
        A largura da janela, que abrange `2**bits` bytes.

    Returns
    -------
    bool
        True quando nenhuma região cruza um múltiplo da janela.
    """
    return all(
        base >> bits == (base + size - 1) >> bits for _, base, size in regions
    )


def window_bits(
    rom: tuple[str, int, int] | None, ram: tuple[str, int, int] | None
) -> int | None:
    """Acha a janela de tag mais estreita que comporta as regiões.

    Parameters
    ----------
    rom : tuple of (str, int, int) or None
        A região da memória de instruções, quando nomeada.
    ram : tuple of (str, int, int) or None
        A região da memória de dados, quando nomeada.

    Returns
    -------
    int or None
        A menor largura de `MIN_WINDOW_BITS` (64 MiB) a
        `MAX_WINDOW_BITS` (512 MiB) tal que cada região fique em uma
        janela alinhada de `2**width` bytes; None quando nenhuma fica.
    """
    regions = [r for r in (rom, ram) if r]
    for bits in range(MIN_WINDOW_BITS, MAX_WINDOW_BITS + 1):
        if _fits(regions, bits):
            return bits
    return None


def cache_window_bits(platform: dict[str, Any]) -> int:
    """Nomeia a janela de tag que o mapa da plataforma precisa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    int
        A largura em bits da janela da tag das caches
        (`MIN_WINDOW_BITS` quando nenhuma região precisa de mais, e
        também quando as regiões não cabem em nenhuma janela, o que
        `problems` recusa com uma cache), nunca acima de `address_bits`,
        porque uma plataforma com espaço de endereços mais estreito que
        a janela tem o espaço todo como janela.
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
    """Confere que cada região cabe numa janela alinhada da tag."""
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
    """Confere que cada cache fica sobre uma memória no barramento.

    Parameters
    ----------
    memory : Memory
        A escolha.

    Returns
    -------
    list of Mismatch
        V-C1 quando a cache de instruções tem a memória de instruções
        dentro do núcleo e V-C2 quando a cache de dados tem a memória de
        dados dentro do núcleo, porque cada cache pertence a uma região
        e precisa dela no barramento (`MEM_INSTR_ON_BUS`,
        `MEM_DATA_ON_BUS`).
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
    """Confere o que as memórias no barramento e as tags impõem (V3).

    A janela do roteador de regiões do SoC segue o fim da memória de
    instruções, então o tamanho da memória de instruções não tem limite
    próprio.

    Parameters
    ----------
    memory : Memory
        A escolha.
    rom : tuple of (str, int, int) or None
        A região da memória de instruções, quando nomeada.
    ram : tuple of (str, int, int) or None
        A região da memória de dados, quando nomeada.

    Returns
    -------
    list of Mismatch
        Uma cache sobre uma memória fora do barramento e uma região que
        não cabe em nenhuma janela alinhada da tag da cache.
    """
    return _bus_problems(memory) + _window_problems(memory, rom, ram)


def _host_problems(
    memory: Memory,
    platform: dict[str, Any],
    ram: tuple[str, int, int] | None,
) -> list[Mismatch]:
    """Confere as palavras que o hospedeiro compartilha atrás da cache.

    Parameters
    ----------
    memory : Memory
        A escolha.
    platform : dict of {str: Any}
        A plataforma carregada.
    ram : tuple of (str, int, int) or None
        A região da memória de dados, quando nomeada.

    Returns
    -------
    list of Mismatch
        Uma cache precisa de `reserved.fromhost`, na última página da
        memória de dados, que a cache contorna.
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
    last = (ram[1] + ram[2] - 1) // PAGE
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
    """Recusa as flags externas antigas de `generate.vhdl` com `memory`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um por `instr_external` ou `data_external` achado.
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
    """Recusa o controlador FLASH sobre instruções gravadas só por JTAG.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um quando `FLASH_CTRL` é um periférico e a memória de instruções
        é a sdram ou a sram, que o núcleo não consegue apagar nem
        programar, então o periférico não teria chip a comandar.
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
    """Confere a escolha de memória contra o mapa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Vazio quando a plataforma não tem `memory` ou ela é válida.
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
    """Lista as observações que a escolha merece, que não são erros.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of str
        Os pinos que nenhum grupo tem, os papéis obrigatórios sem pino e
        o caminho que os periféricos precisam em toda combinação.
    """
    found = [str(note) for note in platform.get("_group_notes", [])]
    if resolve(platform) is not None and peripheral_list(platform):
        found.append(
            "peripherals need the external bus path to the "
            "interconnect in every combination"
        )
    return found


def addr_width_names(platform: dict[str, Any]) -> list[str]:
    """Nomeia as memórias cuja largura a simulação recebe.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of str
        `config.addr_widths` quando a plataforma o lista; senão, com uma
        escolha em `memory`, a memória de boot e cada memória interna (a
        externa é um chip que o topo dimensiona sozinho); senão vazio.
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
    """Nomeia os genéricos do topo de simulação que a escolha fixa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: str or bool}
        `INSTR_ON_BUS`, `DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`,
        `MEM_L1I_SIZE_BITS` e `MEM_L1D_SIZE_BITS`, e
        `CACHE_WINDOW_BITS` quando o mapa precisa de uma janela maior
        que o padrão das caches (64 MiB); vazio sem um `memory`.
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
    """Descobre se as duas memórias são externas.

    Parameters
    ----------
    spec : dict of {str: Any}
        A seção `generate.vhdl`, que pode fixar `instr_external` e
        `data_external` quando a plataforma não tem `memory`.
    memory : Memory or None
        A escolha de memória, que prevalece quando há uma.

    Returns
    -------
    tuple of (bool or None, bool or None)
        A memória de instruções e a memória de dados; None onde nada
        fixa a escolha.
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
    """Escreve as constantes VHDL das caches.

    Parameters
    ----------
    memory : Memory
        A escolha.
    window : int, optional
        A largura da janela da tag (veja `cache_window_bits`).

    Returns
    -------
    str
        `MEM_L1I`, `MEM_L1D`, `MEM_L1I_SIZE_BITS`,
        `MEM_L1D_SIZE_BITS`, `MEM_L1I_WINDOW_BITS` e
        `MEM_L1D_WINDOW_BITS`, cada uma com o seu comentário.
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
    """Lê o dispositivo de que a memória de instruções é feita.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    str or None
        O `device` de `memory.instr` (`nor`, `sdram`, ...), ou None
        quando a plataforma não nomeia um.
    """
    section = platform_dict(platform, "memory")
    rom = section.get("instr")
    if not isinstance(rom, dict):
        return None
    device = cast("dict[str, Any]", rom).get("device")
    return None if device is None else str(device)
