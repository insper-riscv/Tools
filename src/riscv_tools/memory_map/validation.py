"""Confere a consistência do mapa antes de ler qualquer cópia."""

from typing import Any, cast

from riscv_tools.core_map.core_profile import CORE_PARAMETERS
from riscv_tools.core_map.profile import (
    RV32_XLEN,
    profile_name,
    xlen_of,
)
from riscv_tools.interrupt_map import timers
from riscv_tools.memory_choice import (
    memory,
    memory_problems,
    several,
    sram_split,
)
from riscv_tools.memory_map import external, storage, trace_windows
from riscv_tools.memory_map.core import (
    DEFAULT_ADDRESS_BITS,
    Mismatch,
    address_bits,
    peripheral_list,
    platform_dict,
    platform_list,
    strict_periph,
)
from riscv_tools.memory_map.expressions import evaluate

LEGACY_FIELDS = ("id", "offset", "padding")


def hex_text(value: int) -> str:
    """Formata um inteiro em hexadecimal, com o sinal na frente.

    Parameters
    ----------
    value : int
        O número.

    Returns
    -------
    str
        `0x1F`, ou `-0x8` para um valor negativo.
    """
    return f"-0x{-value:X}" if value < 0 else f"0x{value:X}"


def span(base: int, size: int) -> str:
    """Formata um intervalo de endereços para as mensagens.

    Parameters
    ----------
    base : int
        O primeiro endereço.
    size : int
        O comprimento em bytes.

    Returns
    -------
    str
        `0xBASE-0xEND`.
    """
    return f"0x{base:X}-0x{base + size:X}"


def overlaps(label: str, spans: list[tuple[str, int, int]]) -> list[Mismatch]:
    """Acha pares de intervalos que se sobrepõem.

    Parameters
    ----------
    label : str
        O que os intervalos são, para a mensagem (`regions`,
        `reserved`).
    spans : list of tuple of (str, int, int)
        `(name, base, size)` de cada intervalo.

    Returns
    -------
    list of Mismatch
        Um por par sobreposto.
    """
    return [
        Mismatch("platform", "", f"{label} {name_a} and {name_b} overlap")
        for i, (name_a, base_a, size_a) in enumerate(spans)
        for name_b, base_b, size_b in spans[i + 1 :]
        if base_a < base_b + size_b and base_b < base_a + size_a
    ]


def _boot_problems(
    boot: dict[str, Any],
    spans: list[tuple[str, int, int]],
    execs: list[tuple[str, int, int]],
) -> list[Mismatch]:
    """Confere os pontos de entrada do boot contra as regiões.

    Parameters
    ----------
    boot : dict of {str: Any}
        A seção `boot` da plataforma.
    spans : list of tuple of (str, int, int)
        Todas as regiões, na ordem da declaração (a primeira é a memória
        de boot).
    execs : list of tuple of (str, int, int)
        As regiões executáveis.

    Returns
    -------
    list of Mismatch
        `entry` fora de toda região executável e `wait_restart` fora da
        primeira região.
    """
    problems: list[Mismatch] = []
    if "entry" in boot and not any(
        b <= evaluate(boot["entry"]) < b + s for _, b, s in execs
    ):
        problems.append(
            Mismatch(
                "platform", "", "boot.entry is not inside an executable region"
            )
        )
    if "wait_restart" in boot and spans:
        name, base, size = spans[0]
        if not base <= evaluate(boot["wait_restart"]) < base + size:
            problems.append(
                Mismatch(
                    "platform", "", f"boot.wait_restart is not inside {name}"
                )
            )
    return problems


def _bits(
    platform: dict[str, Any], xlen: int | None
) -> tuple[int, list[Mismatch]]:
    """Lê a largura do endereço.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    xlen : int or None
        A largura dos registradores, ou None para lê-la do perfil.

    Returns
    -------
    tuple of (int, list of Mismatch)
        A largura (32 quando `address_bits` é inválido) e o problema
        V-A1, se houver.
    """
    try:
        return address_bits(platform, xlen), []
    except ValueError as error:
        return DEFAULT_ADDRESS_BITS, [
            Mismatch("platform", "", f"V-A1 {error}")
        ]


def _removed_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Recusa as chaves que os endereços livres removeram.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um por `periph_window` no topo e por `ext_base` ou `periph_base`
        em `generate.vhdl`, porque o núcleo não conhece mais uma janela
        externa ou de periféricos.
    """
    vhdl = cast(
        dict[str, Any], platform_dict(platform, "generate").get("vhdl") or {}
    )
    found = [("periph_window", platform)] + [
        (f"generate.vhdl.{key}", vhdl) for key in ("ext_base", "periph_base")
    ]
    return [
        Mismatch(
            "platform",
            "",
            f"V-P6 {name.rsplit('.', 1)[-1]} is no longer accepted: the "
            "core does not know the peripheral window; give each "
            "peripheral its `base` and `size`",
        )
        for name, where in found
        if name.rsplit(".", 1)[-1] in where
    ]


def _core_map_problems(platform: dict[str, Any], bits: int) -> list[Mismatch]:
    """Confere a ordem das regiões do núcleo (V-M1 a V-M5).

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, em que `config` ou `generate.vhdl`
        nomeia a memória de instruções e a memória de dados em `instr` e
        `data`.
    bits : int
        A largura do endereço físico.

    Returns
    -------
    list of Mismatch
        A BOOT_MEMORY (a primeira região) precisa começar em 0 e
        terminar na memória de instruções ou antes, que tem tamanho
        positivo e termina na memória de dados ou antes, que tem tamanho
        positivo e cabe no espaço de endereços. Vazio quando a
        plataforma não nomeia nem a memória de instruções nem a memória
        de dados.
    """
    flash = memory.region_span(platform, "instr")
    ram = memory.region_span(platform, "data")
    regions = platform_list(platform, "regions")
    if flash is None or ram is None or not regions:
        return []
    boot = evaluate(regions[0]["base"]), evaluate(regions[0]["size"])
    checks = [
        ("V-M1", "the BOOT_MEMORY must start at address 0", boot[0] == 0),
        (
            "V-M2",
            "the BOOT_MEMORY must end before the instruction memory "
            f"{flash[0]}",
            sum(boot) <= flash[1],
        ),
        (
            "V-M3",
            f"the instruction memory {flash[0]} needs a positive size",
            flash[2] > 0,
        ),
        (
            "V-M4",
            f"the instruction memory {flash[0]} must end "
            f"before the data memory {ram[0]}",
            flash[1] + flash[2] <= ram[1],
        ),
        (
            "V-M5",
            f"the data memory {ram[0]} needs a positive "
            f"size and must fit 2**{bits} bytes",
            ram[2] > 0 and ram[1] + ram[2] <= 1 << bits,
        ),
    ]
    return [
        Mismatch("platform", "", f"{code} {text}")
        for code, text, ok in checks
        if not ok
    ]


def _sign_problems(
    platform: dict[str, Any],
    spans: list[tuple[str, int, int]],
    reserved: list[tuple[str, int, int]],
) -> list[Mismatch]:
    """Recusa um endereço negativo e um tamanho que não é positivo."""
    found = [
        Mismatch(
            "platform",
            "",
            f"{name}: the base {hex_text(base)} is negative"
            if base < 0
            else f"{name}: the size {size} is not positive",
        )
        for name, base, size in spans + reserved
        if base < 0 or size <= 0
    ]
    boot = platform_dict(platform, "boot")
    points = [
        (f"boot.{key}", boot[key])
        for key in ("entry", "wait_restart")
        if key in boot
    ] + [
        (f"peripheral {item.get('name')}", item["base"])
        for item in platform_list(platform, "peripherals")
        if "base" in item
    ]
    return found + [
        Mismatch("platform", "", f"{name}: the address {value} is negative")
        for name, value in points
        if evaluate(value) < 0
    ]


def validate_platform(
    platform: dict[str, Any],
    generics: dict[str, bool | int] | None = None,
    xlen: int | None = None,
) -> list[Mismatch]:
    """Confere a consistência do mapa antes de ler qualquer cópia.

    As regiões não podem se sobrepor; as palavras reservadas precisam
    ficar dentro de uma região de memória de dados sem se sobrepor; a
    entrada do boot precisa estar em uma região executável e
    `wait_restart` na primeira; todo periférico precisa ter uma janela
    alinhada que não se sobrepõe a outro periférico nem a uma região
    (veja `_peripheral_problems`); as três regiões que o núcleo conhece
    precisam estar em ordem (veja `_core_map_problems`); a largura
    `address_bits` precisa atender V-A1 a V-A6 (veja
    `_address_problems`); e a escolha `memory`, quando há uma, precisa
    ser bem formada e caber no mapa (veja `memory.problems`).

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    generics : dict of {str: bool or int}, optional
        Os genéricos do perfil, para as falhas de acesso do V-A5; sem
        eles essa checagem é pulada.
    xlen : int, optional
        A largura dos registradores do V-A2 e V-A5, no lugar da do
        perfil da plataforma.

    Returns
    -------
    list of Mismatch
        Os problemas; vazio quando o mapa é consistente.
    """
    regions = platform_list(platform, "regions")
    spans = [
        (r["name"], evaluate(r["base"]), evaluate(r["size"])) for r in regions
    ]
    rams = [
        s
        for s, r in zip(spans, regions, strict=True)
        if r.get("kind") == "ram"
    ]
    reserved = [
        (n, evaluate(v["base"]), evaluate(v["size"]))
        for n, v in platform_dict(platform, "reserved").items()
    ]
    execs = [s for s, r in zip(spans, regions, strict=True) if r.get("exec")]
    bits, problems = _bits(platform, xlen)
    problems += _sign_problems(platform, spans, reserved)
    problems += overlaps("regions", spans) + overlaps("reserved", reserved)
    problems += [
        Mismatch(
            "platform",
            "",
            f"reserved {name} ({span(base, size)}) is not inside "
            "a data region",
        )
        for name, base, size in reserved
        if not any(b <= base and base + size <= b + s for _, b, s in rams)
    ]
    problems += _boot_problems(platform_dict(platform, "boot"), spans, execs)
    problems += _address_problems(platform, bits, spans, generics, xlen)
    problems += memory_problems.problems(platform) + several.problems(platform)
    problems += sram_split.problems(platform)
    problems += storage.problems(platform)
    problems += _strict_problems(platform) + _removed_problems(platform)
    problems += [
        Mismatch("platform", "", text)
        for text in platform.get("_group_problems", [])
    ]
    problems += _core_map_problems(platform, bits)
    problems += timers.problems(platform) + external.problems(platform)
    problems += trace_windows.problems(platform)
    return problems + _peripheral_problems(
        platform_list(platform, "peripherals"), spans, bits
    )


def _strict_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere que `strict_periph`, quando dado, é booleano (V-S1).

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um problema quando a chave não é booleana; senão vazio.
    """
    try:
        strict_periph(platform)
    except ValueError as error:
        return [Mismatch("platform", "", f"V-S1 {error}")]
    return []


def _xlen(platform: dict[str, Any], xlen: int | None) -> int:
    """Acha a largura dos registradores que uma checagem compara.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    xlen : int or None
        A largura dada por quem chama.

    Returns
    -------
    int
        `xlen` quando dado, senão a do perfil; 32 quando o nome do
        perfil não é válido (as checagens de perfil relatam isso).
    """
    if xlen is not None:
        return xlen
    try:
        return xlen_of(platform)
    except ValueError:
        return RV32_XLEN


def _boot_address_problems(boot: dict[str, Any], bits: int) -> list[Mismatch]:
    """Confere que os endereços do boot estão no espaço (V-A6).

    Parameters
    ----------
    boot : dict of {str: Any}
        A seção `boot` da plataforma.
    bits : int
        A largura do endereço físico.

    Returns
    -------
    list of Mismatch
        Um por `entry` ou `wait_restart` em `2**bits` ou acima.
    """
    return [
        Mismatch(
            "platform",
            "",
            f"V-A6 boot.{key} 0x{evaluate(boot[key]):X} is outside the "
            f"address space of address_bits {bits} (2**{bits} = "
            f"0x{1 << bits:X})",
        )
        for key in ("entry", "wait_restart")
        if key in boot and evaluate(boot[key]) >= 1 << bits
    ]


# Largura do endereço físico que o PMP cobre, sem a MMU.
_PMP_ADDRESS_BITS = {32: 34, 64: 56}


def _pmp_width_problems(
    platform: dict[str, Any], bits: int, width: int
) -> list[Mismatch]:
    """Recusa um endereço mais largo que o do PMP (V-A7)."""
    chosen = cast("dict[str, str]", platform.get(CORE_PARAMETERS) or {})
    limit = _PMP_ADDRESS_BITS[width]
    if chosen.get("PRIV_PMP_ENTRIES", "0") == "0" or bits <= limit:
        return []
    return [
        Mismatch(
            "platform",
            "",
            f"V-A7 address_bits {bits} is above the {limit} bits that the "
            f"PMP covers in RV{width}: ADDR_BITS acima do limite do PMP",
        )
    ]


def _address_problems(
    platform: dict[str, Any],
    bits: int,
    spans: list[tuple[str, int, int]],
    generics: dict[str, bool | int] | None,
    xlen: int | None,
) -> list[Mismatch]:
    """Confere a largura do endereço contra o resto (V-A2 a V-A7).

    V-A1 (o campo é um inteiro de 1 a 64) é conferido quando o campo é
    lido, e V-A4 (a janela dos periféricos) junto com as regiões e os
    periféricos.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    bits : int
        A largura do endereço físico.
    spans : list of tuple of (str, int, int)
        Todas as regiões, como `(name, base, size)`.
    generics : dict of {str: bool or int} or None
        Os genéricos do perfil; sem eles o V-A5 é pulado.
    xlen : int or None
        A largura dos registradores, ou None para lê-la do perfil.

    Returns
    -------
    list of Mismatch
        V-A2 (acima de `xlen` bits), V-A3 (uma região além de `2**bits`
        bytes), V-A5 (uma largura abaixo de `xlen` exige as falhas de
        acesso), V-A6 (um endereço de boot além de `2**bits`) e V-A7
        (com PMP, uma largura acima de 34 bits em RV32 ou 56 em RV64).
    """
    width = _xlen(platform, xlen)
    problems: list[Mismatch] = []
    if bits > width:
        problems.append(
            Mismatch(
                "platform",
                "",
                f"V-A2 address_bits {bits} is above XLEN {width} of the "
                f"core (type {width}, profile {profile_name(platform)}): "
                "ADDR_BITS maior que XLEN",
            )
        )
    problems += _pmp_width_problems(platform, bits, width)
    problems += [
        Mismatch(
            "platform",
            "",
            f"V-A3 region {name} "
            f"({span(base, size)}) does not fit "
            f"address_bits {bits} (2**{bits} = 0x{1 << bits:X} bytes)",
        )
        for name, base, size in spans
        if base + size > 1 << bits
    ]
    if (
        generics is not None
        and bits < width
        and not generics.get("priv_access_faults")
    ):
        problems.append(
            Mismatch(
                "platform",
                "",
                f"V-A5 address_bits {bits} is below xlen {width} but the "
                "profile lacks priv_access_faults (the AccessFaults "
                "extra), which an access above the window needs to "
                "raise an access fault",
            )
        )
    return problems + _boot_address_problems(
        platform_dict(platform, "boot"), bits
    )


def _legacy_problems(raw: dict[str, Any]) -> list[Mismatch]:
    """Recusa os campos que a janela derivada de `size` substituiu.

    Parameters
    ----------
    raw : dict of {str: Any}
        Uma entrada de `peripherals`, como escrita.

    Returns
    -------
    list of Mismatch
        Um por `id`, `offset` e `padding`, com a migração: a entrada dá
        a `base` absoluta (`id: 5` vira `base: 0xD0000000`) e o `size`
        em bytes dos registradores.
    """
    return [
        Mismatch(
            "platform",
            "",
            f"V-P1 peripheral {raw.get('name')}: `{key}` is no longer "
            "accepted; give `base` (the absolute address, aligned to the "
            "window, so `id: 5` becomes `base: 0xD0000000`) and `size` "
            "(the bytes of registers)",
        )
        for key in LEGACY_FIELDS
        if key in raw
    ]


def _window_problems(item: dict[str, Any], bits: int) -> list[Mismatch]:
    """Confere o tamanho, o alinhamento e o espaço de um periférico.

    Parameters
    ----------
    item : dict of {str: Any}
        Um periférico completado por `peripheral_list`, com `base` e
        `size`.
    bits : int
        A largura do endereço físico.

    Returns
    -------
    list of Mismatch
        V-P1 para um tamanho que não é positivo, V-P2 para uma base que
        não é múltiplo da janela e V-A4 para uma janela que passa de
        `2**bits`.
    """
    name, base, size = item["name"], int(item["base"]), int(item["size"])
    if size <= 0:
        return [
            Mismatch(
                "platform",
                "",
                f"V-P1 peripheral {name}: `size` must be positive",
            )
        ]
    window = int(item["window"])
    found: list[Mismatch] = []
    if base % window:
        found.append(
            Mismatch(
                "platform",
                "",
                f"V-P2 peripheral {name} base 0x{base:X} is not aligned "
                f"to its window of 0x{window:X} bytes (size 0x{size:X})",
            )
        )
    if base + window > 1 << bits:
        found.append(
            Mismatch(
                "platform",
                "",
                f"V-A4 peripheral {name} window ({span(base, window)}) "
                f"does not fit address_bits {bits}",
            )
        )
    return found


def _peripheral_problems(
    peripherals: list[dict[str, Any]],
    spans: list[tuple[str, int, int]],
    bits: int,
) -> list[Mismatch]:
    """Confere os periféricos contra o espaço e as regiões.

    Cada entrada dá `base` e `size` e nenhum dos campos removidos
    (V-P1), a base é alinhada à janela (V-P2), duas janelas não se
    sobrepõem (V-P4), nenhuma janela se sobrepõe a uma região (V-P5) e a
    janela fica dentro do espaço de endereços (V-A4).

    Parameters
    ----------
    peripherals : list of dict of {str: Any}
        A seção `peripherals`, como escrita.
    spans : list of tuple of (str, int, int)
        Todas as regiões, como `(name, base, size)`.
    bits : int
        A largura do endereço físico.

    Returns
    -------
    list of Mismatch
        Os problemas; vazio quando os periféricos são consistentes.
    """
    problems: list[Mismatch] = []
    windows: list[tuple[str, int, int]] = []
    for raw in peripherals:
        problems += _legacy_problems(raw)
        missing = [key for key in ("base", "size") if key not in raw]
        if missing:
            problems.append(
                Mismatch(
                    "platform",
                    "",
                    f"V-P1 peripheral {raw.get('name')}: `base` and `size` "
                    f"are needed, `{missing[0]}` is missing",
                )
            )
            continue
        item = _completed(raw)
        problems += _window_problems(item, bits)
        if "window" in item:
            windows.append(
                (str(item["name"]), int(item["base"]), int(item["window"]))
            )
    problems += _overlap_problems(windows, windows, "V-P4 peripherals", True)
    return problems + _overlap_problems(
        windows, spans, "V-P5 peripheral", False
    )


def _completed(raw: dict[str, Any]) -> dict[str, Any]:
    """Avalia os números de uma entrada e deriva a janela dela.

    Parameters
    ----------
    raw : dict of {str: Any}
        Uma entrada de `peripherals` que tem `base` e `size`.

    Returns
    -------
    dict of {str: Any}
        A entrada com `base`, `size` e `window` (quando `size` é
        positivo) como números.
    """
    return peripheral_list({"peripherals": [raw]})[0]


def _overlap_problems(
    first: list[tuple[str, int, int]],
    second: list[tuple[str, int, int]],
    label: str,
    same: bool,
) -> list[Mismatch]:
    """Acha janelas que ocupam os bytes de outra janela ou região.

    Parameters
    ----------
    first : list of tuple of (str, int, int)
        `(name, base, size)` de cada janela de periférico.
    second : list of tuple of (str, int, int)
        As janelas (`same`) ou as regiões a comparar.
    label : str
        O começo da mensagem, com o código da regra.
    same : bool
        As duas listas são uma só, então cada par conta uma vez.

    Returns
    -------
    list of Mismatch
        Um por par sobreposto.
    """
    found: list[Mismatch] = []
    for i, (name_a, base_a, size_a) in enumerate(first):
        for name_b, base_b, size_b in second[i + 1 :] if same else second:
            if base_a < base_b + size_b and base_b < base_a + size_a:
                found.append(
                    Mismatch(
                        "platform",
                        "",
                        f"{label} {name_a} and {name_b} overlap: "
                        f"{span(base_a, size_a)} and "
                        f"{span(base_b, size_b)}",
                    )
                )
    return found
