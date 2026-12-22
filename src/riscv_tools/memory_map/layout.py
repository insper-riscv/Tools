"""O layout de memória de uma plataforma, escrito em blocos.

O YAML da plataforma descreve as memórias do núcleo em um bloco `memory`
com três nomes fixos, e os periféricos como um mapeamento por nome:

```yaml
memory:
  boot:                  # executável, sempre no endereço 0
    base: 0x00000000
    size: 4K
    storage: lut         # omitido é block (os blocos de RAM)
  instructions:          # executável; um ou vários segmentos
    - type: emulated     # flash, sdram, sram, onchip ou emulated
      base: 0x00001000
      size: 252K
      on_bus: true       # pelo barramento (true) ou pela porta
      latency:           # só a memória emulada
        first: 24
        next: 4
      sector_bytes: 4096
      storage: lut       # emulated ou onchip; omitido é block
      offset: 0x1000     # sdram ou sram: byte do chip onde começa
      cache:             # presente: a cache de instruções existe
        size_bits: 32768
  data:                  # não executável; um ou vários segmentos
    - type: sdram
      base: 0x40000000
      size: 64M
      on_bus: true
      fetch: false       # só sdram: a porta alcança a memória de dados
      cache:
        size_bits: 32768
peripherals:             # a ordem é a ordem de `<NAME>_INDEX`
  UART:
    base: 0xC0000000
    size: 16
```

`type` diz o que a memória é: `flash` (um chip NOR), `sdram`, `sram`,
`onchip` (blocos da FPGA) ou `emulated` (blocos da FPGA com a latência
de um chip). `instructions` aceita os cinco tipos, e `data` aceita todos
menos `flash`, que a CPU não escreve por um acesso comum. `on_bus:
false` quer dizer que o núcleo lê a memória direto pela própria porta, e
`on_bus: true` que ele a lê pelo barramento, então `onchip` é `on_bus:
false` e todos os outros tipos (`emulated`, `sdram`, `sram`, `flash`)
são `on_bus: true`. `on_bus` é dado nos dois segmentos ou em nenhum (a
escolha então vem de `--memory`).

`offset` (opcional, só `sdram`) é o byte do chip onde o segmento começa.
Dois segmentos que dividem o chip o dão nos dois (veja
`riscv_tools.memory_choice.chip_split`).

A primeira memória de instruções começa onde a memória de boot termina
(com os bancos A e B, também no próximo setor da flash), e uma `base`
que deixa um buraco ali é recusada. Os dois lados aceitam várias
memórias, dentro dos limites que `riscv_tools.memory_map.segments`
define. As memórias de instruções podem ficar em qualquer lugar acima
sem se sobrepor, assim como as de dados, que ficam acima de todas elas;
uma `base` omitida segue o segmento anterior, e o que fica entre duas
memórias é um buraco que lê zero.

O resto do Tools lê as listas `regions` (`BOOT_MEMORY`, `INSTR`,
`DATA`), a seção `memory` das quatro escolhas (`instr`, `data`,
`icache`, `dcache`) e a lista `peripherals`, então `normalize_layout` as
deriva. `INSTR` e `DATA` são os envelopes dos segmentos de cada lado,
que `riscv_tools.memory_map.segments` lê e a plataforma guarda em
`_segments`. As chaves antigas são recusadas com o modo de migrar.
"""

from typing import Any, cast

from riscv_tools.mapping_access import subdict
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
# Os campos de uma cache de dados que o layout leva para o segmento.
_CACHE_KEYS = ("size_bits", "write_buffer", "scratch_kib", "scratch_base")


def _boot(raw: Any) -> dict[str, Any]:
    """Lê `memory.boot`.

    Parameters
    ----------
    raw : Any
        O valor.

    Returns
    -------
    dict of {str: Any}
        A região `BOOT_MEMORY`, com `base`, `size`, só de leitura e
        executável.

    Raises
    ------
    ValueError
        Se tiver outras chaves além de `base`, `size` e `storage`, ou o
        `storage` não for um de `STORAGES`.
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
    """Escreve a entrada das quatro escolhas (`instr` ou `data`).

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.
    where : str
        `memory.instructions` ou `memory.data`, para a mensagem.

    Returns
    -------
    dict of {str: Any}
        `external` e, conforme o `type`, `backend` e `device`, com a
        `latency` e o `sector_bytes` que o segmento tem.

    Raises
    ------
    ValueError
        Se um tipo fora do núcleo não estiver no barramento.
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
    """Diz se a plataforma declara a escolha de memória.

    Parameters
    ----------
    segments : list of dict of {str: Any}
        Os segmentos de `instructions` e de `data`.

    Returns
    -------
    bool
        False quando nenhum segmento dá `on_bus` ou uma `cache`.

    Raises
    ------
    ValueError
        Se só um segmento der `on_bus`, ou um tipo fora do núcleo vier
        sem ele.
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
    """Escreve a entrada de um lado de várias cuja primeira é `onchip`.

    O lado fica no barramento, com a cache do primeiro segmento que não
    é `onchip`; o bloco da FPGA é uma memória emulada. O `fetch`, só dos
    dados, continua o do primeiro segmento.

    Parameters
    ----------
    listed : list of dict of {str: Any}
        Os segmentos, dois ou mais.

    Returns
    -------
    tuple of (dict of {str: Any}, Any)
        A entrada e a cache, None sem uma.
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
    """Escreve a seção `memory` das quatro escolhas.

    Parameters
    ----------
    sides : list of list of dict of {str: Any}
        Os segmentos de `instructions` e os de `data`.

    Returns
    -------
    dict of {str: Any} or None
        `instr`, `data`, `icache` e `dcache`; None quando nenhum
        segmento dá `on_bus` ou uma `cache` (a escolha fica de fora).

    Raises
    ------
    ValueError
        Se só um segmento der `on_bus`, ou um segmento estiver fora do
        núcleo sem ele.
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
    """Lê `role` ou `roles` de um bloco do GPIO.

    Parameters
    ----------
    where : str
        O caminho da entrada, para as mensagens.
    value : dict of {str: Any}
        A entrada.

    Returns
    -------
    list of str
        Os papéis.

    Raises
    ------
    ValueError
        Se `role` e `roles` forem escritos os dois ou nenhum, ou um
        papel não puder ser um GPIO.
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
    """Lê os papéis de um bloco de grupos.

    Parameters
    ----------
    where : str
        O caminho da entrada, para as mensagens.
    kind : str
        `gpio` ou `seg_display`.
    value : dict of {str: Any}
        A entrada.

    Returns
    -------
    list of str
        `role` ou `roles`; `display` para um `seg_display`.

    Raises
    ------
    ValueError
        Se os papéis faltarem, forem desconhecidos ou os dois escritos.
    """
    if kind == "seg_display":
        if "roles" in value or value.get("role", "display") != "display":
            raise ValueError(f"{where} shows only the role display")
        return ["display"]
    return _gpio_roles(where, value)


def _timer(name: str, value: dict[str, Any]) -> dict[str, Any]:
    """Lê uma entrada de `kind: timer`.

    Parameters
    ----------
    name : str
        A chave da entrada.
    value : dict of {str: Any}
        A entrada.

    Returns
    -------
    dict of {str: Any}
        A entrada com o `name`, `kind`, `base` e `size`.

    Raises
    ------
    ValueError
        Se faltar `base` ou `size` ou a entrada tiver outra chave.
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
    """Lê uma entrada de `peripherals`.

    Parameters
    ----------
    name : str
        A chave da entrada.
    value : dict of {str: Any}
        A entrada.

    Returns
    -------
    dict of {str: Any}
        A entrada com o `name`; um bloco de grupos (`kind`) tem `roles`
        como lista e nenhum `size`.

    Raises
    ------
    ValueError
        Se um bloco de grupos não for bem formado.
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
    """Transforma o mapeamento de periféricos na lista que o Tools lê.

    Parameters
    ----------
    raw : Any
        O valor de `peripherals`, um mapeamento por nome, na ordem do
        arquivo.

    Returns
    -------
    list of dict of {str: Any}
        Uma entrada por periférico, com `name`, `base` e `size`, na
        ordem do arquivo, que é a ordem de `<NAME>_INDEX`.

    Raises
    ------
    ValueError
        Se `peripherals` for uma lista (a forma antiga) ou uma entrada
        não for um mapeamento.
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
    """Deriva `regions`, `memory` e `peripherals` para o Tools.

    Parameters
    ----------
    data : dict of {str: Any}
        A plataforma como lida, alterada no lugar.

    Raises
    ------
    ValueError
        Se a plataforma tiver a lista `regions` antiga ou as quatro
        escolhas antigas em `memory`, ou um bloco não for válido.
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
    flash = subdict(data, "instr_banks")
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
    """Copia as chaves listadas que a origem tem."""
    return {k: source[k] for k in keys if k in source}


def _segment_of(
    region: dict[str, Any], entry: dict[str, Any] | None, cache: Any
) -> dict[str, Any]:
    """Escreve um segmento a partir da região e das quatro escolhas.

    Parameters
    ----------
    region : dict of {str: Any}
        A região.
    entry : dict of {str: Any} or None
        A entrada `instr` ou `data`; None sem uma escolha em `memory`.
    cache : Any
        A entrada `icache` ou `dcache`, ou None.

    Returns
    -------
    dict of {str: Any}
        O segmento.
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
    """Escreve o bloco `memory` de uma plataforma na forma interna.

    Parameters
    ----------
    regions : list of dict of {str: Any}
        As regiões de boot, da memória de instruções e da memória de
        dados, nessa ordem.
    choice : Any
        A seção das quatro escolhas, ou None.

    Returns
    -------
    dict of {str: Any}
        `boot`, `instructions` e `data`.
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
    """Escreve um periférico como o arquivo o tem.

    Parameters
    ----------
    entry : dict of {str: Any}
        O periférico na forma interna.

    Returns
    -------
    dict of {str: Any}
        Sem `name`; um bloco de grupos também sem o `size` e o `plan`
        derivados, e com `role` ou `roles`.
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
    """Escreve a lista de periféricos como um mapeamento por nome.

    Parameters
    ----------
    items : Any
        A lista, na forma interna.

    Returns
    -------
    dict of {str: dict of {str: Any}}
        As entradas sem `name`, na ordem da lista.
    """
    return {
        str(p["name"]): _written(p)
        for p in cast("list[dict[str, Any]]", items)
    }


def to_layout(platform: dict[str, Any]) -> dict[str, Any]:
    """Escreve na forma em blocos uma plataforma da forma interna.

    Parameters
    ----------
    platform : dict of {str: Any}
        Uma plataforma com a lista `regions` (boot, memória de
        instruções e memória de dados, nessa ordem), a seção opcional
        `memory` das quatro escolhas e a lista `peripherals`.

    Returns
    -------
    dict of {str: Any}
        Uma cópia com `memory` em blocos e `peripherals` como um
        mapeamento.
    """
    derived = ("regions", SEGMENTS_KEY)
    out = {k: v for k, v in platform.items() if k not in derived}
    regions = cast("list[dict[str, Any]]", platform.get("regions") or [])
    if regions:
        out["memory"] = _memory_block(regions, platform.get("memory"))
    if "peripherals" in out:
        out["peripherals"] = _peripheral_map(out["peripherals"])
    return out
