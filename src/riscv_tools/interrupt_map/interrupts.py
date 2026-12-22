"""A ligação das interrupções de uma plataforma, o CLINT e o seu tick.

Uma plataforma que tem as interrupções de máquina lista o `CLINT` (e,
para as linhas externas, `EXT_IRQ`) entre os seus `peripherals` e diz em
`interrupts` quão rápido é o clock dela e quão rápido o `mtime` conta:

```yaml
interrupts:
  clock_hz: 50000000   # clock do domínio do núcleo e do CLINT
  mtime_hz: 1000000    # taxa com que o mtime do CLINT conta
```

Com `clocks.core` na plataforma o `clock_hz` é omitido, porque ele é o
clock do núcleo arredondado para um número inteiro de ciclos por tick.

O `mtime` do CLINT é um contador próprio, definido por essa taxa. Ele é
independente do CSR `time` do Zicntr, que o núcleo atende.

Uma plataforma com o PLIC o lista entre os seus `peripherals` (com um
`size`, a janela que o PLIC decodifica, de pelo menos 0x200008 bytes e
uma potência de dois) e o descreve em `interrupts`:

```yaml
peripherals:
  PLIC:
    base: 0xF0000000
    size: 4M
interrupts:
  clock_hz: 50000000
  mtime_hz: 1000000
  plic: {priority_bits: 3}
  sources:                 # os ids das linhas ligadas ao PLIC
    - {name: UART, id: 1}
```

Os temporizadores (`kind: timer`, veja
`riscv_tools.interrupt_map.timers`) não precisam de linha em `sources`,
porque cada um ganha a sua, na ordem de `peripherals`. Um temporizador
que `sources` nomeia mantém o número escrito.

O pacote VHDL então também ganha `PLIC_N_SOURCES` (o maior id de fonte),
`PLIC_PRIORITY_BITS`, `PLIC_ADDR_WIDTH` (a janela em palavras, como
potência de dois) e um `IRQ_<NAME>` por fonte; o header do runtime ganha
os registradores do PLIC (`RV32_PLIC_PRIORITY`, `RV32_PLIC_PENDING`,
`RV32_PLIC_ENABLE`, `RV32_PLIC_THRESHOLD`, `RV32_PLIC_CLAIM`) e um
`RV32_IRQ_<NAME>` por fonte.

O pacote VHDL ganha `CLOCK_HZ`, `MTIME_HZ` e `CLINT_TICK_CYCLES` (ciclos
de clock por incremento do `mtime`, o genérico `tick_cycles` do CLINT),
e o header do runtime ganha os três registradores do CLINT e a taxa do
tick para o port do FreeRTOS.
"""

from typing import Any

from riscv_tools.interrupt_map.timers import auto_lines
from riscv_tools.memory_map.core import (
    Mismatch,
    peripheral_list,
    platform_dict,
)
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.external import line_list
from riscv_tools.sdram_clock import sdram_clock

# Deslocamentos em bytes dos registradores dentro da janela de 64 KiB do
# CLINT (o layout do CLINT da SiFive que o port do FreeRTOS espera).
MSIP_OFFSET = 0x0000
MTIMECMP_OFFSET = 0x4000
MTIME_OFFSET = 0xBFF8

CLINT = "CLINT"
PLIC = "PLIC"

# Deslocamentos em bytes dos registradores do PLIC (riscv-plic-1.0.0),
# para o contexto 0.
PLIC_PRIORITY_OFFSET = 0x000000
PLIC_PENDING_OFFSET = 0x001000
PLIC_ENABLE_OFFSET = 0x002000
PLIC_THRESHOLD_OFFSET = 0x200000
PLIC_CLAIM_OFFSET = 0x200004
# Menor janela que guarda os registradores acima, e o máximo de fontes.
PLIC_MIN_WINDOW = 0x200008
PLIC_MAX_SOURCES = 1023
PLIC_MAX_PRIORITY_BITS = 32


def declared(platform: dict[str, Any]) -> bool:
    """Diz se a plataforma tem uma seção `interrupts`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    bool
        True quando a seção está lá.
    """
    return bool(platform_dict(platform, "interrupts"))


def symbols(platform: dict[str, Any]) -> dict[str, int]:
    """Nomeia o tick da seção `interrupts` para as checagens.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: int}
        `INTERRUPTS.tick_cycles` (ciclos de clock por tick do `mtime`);
        vazio sem a seção.
    """
    if not declared(platform):
        return {}
    return {"INTERRUPTS.tick_cycles": tick_cycles(platform)}


def _rates(platform: dict[str, Any]) -> tuple[int, int]:
    """Lê a taxa do clock e a taxa do tick da seção.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    tuple of (int, int)
        `clock_hz` e `mtime_hz`.
    """
    section = platform_dict(platform, "interrupts")
    mtime = evaluate(section["mtime_hz"])
    if "clock_hz" in section:
        return evaluate(section["clock_hz"]), mtime
    return derived_clock_hz(platform, mtime), mtime


def derived_clock_hz(platform: dict[str, Any], mtime: int) -> int:
    """Arredonda o clock do núcleo para ciclos inteiros por tick.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    mtime : int
        A taxa do tick do `mtime`.

    Returns
    -------
    int
        `round(clocks.core / mtime_hz) * mtime_hz`, ou 0 sem o clock do
        núcleo ou com uma taxa de tick que não é positiva.
    """
    rate = sdram_clock.core_hz(platform)
    if rate is None or mtime <= 0:
        return 0
    return round(rate / mtime) * mtime


def tick_cycles(platform: dict[str, Any]) -> int:
    """Conta os ciclos de clock por incremento do `mtime`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    int
        `clock_hz / mtime_hz`.
    """
    clock, mtime = _rates(platform)
    return clock // mtime


def problems(
    platform: dict[str, Any],
    generics: dict[str, bool | int] | None = None,
) -> list[Mismatch]:
    """Confere a seção de interrupções contra o resto da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    generics : dict of {str: bool or int}, optional
        Os genéricos do perfil; sem eles a checagem do perfil é pulada.

    Returns
    -------
    list of Mismatch
        Os problemas; vazio quando a seção é consistente ou ausente.
    """
    if not declared(platform):
        return []
    section = platform_dict(platform, "interrupts")
    has_core_clock = sdram_clock.core_hz(platform) is not None
    needed = ("mtime_hz",) if has_core_clock else ("clock_hz", "mtime_hz")
    found = [
        Mismatch("interrupts", "", f"{key} is missing")
        for key in needed
        if key not in section
    ]
    if found:
        return found
    found = _clock_problems(platform, section, has_core_clock)
    names = {str(p["name"]) for p in peripheral_list(platform)}
    if CLINT not in names:
        found.append(
            Mismatch("interrupts", "", f"the peripherals have no {CLINT}")
        )
    return (
        found + _plic_problems(platform, names) + _profile_problems(generics)
    )


def _clock_problems(
    platform: dict[str, Any], section: dict[str, Any], has_core_clock: bool
) -> list[Mismatch]:
    """Confere o clock_hz contra o clocks.core e contra o mtime_hz."""
    found: list[Mismatch] = []
    clock, mtime = _rates(platform)
    if "clock_hz" in section and has_core_clock:
        derived = derived_clock_hz(platform, mtime)
        if derived and clock != derived:
            found.append(
                Mismatch(
                    "interrupts",
                    "",
                    f"clock_hz {clock} is not clocks.core rounded to whole "
                    f"ticks ({derived}); leave clock_hz out",
                )
            )
    if mtime <= 0 or clock <= 0 or clock % mtime:
        found.append(
            Mismatch(
                "interrupts",
                "",
                f"clock_hz {clock} is not a multiple of mtime_hz {mtime}",
            )
        )
    return found


def _plic_problems(
    platform: dict[str, Any], names: set[str]
) -> list[Mismatch]:
    """Confere a janela do PLIC e a lista de fontes.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    names : set of str
        Os nomes dos periféricos.

    Returns
    -------
    list of Mismatch
        Os problemas; vazio sem `sources` e `plic`.
    """
    section = platform_dict(platform, "interrupts")
    if "sources" not in section and "plic" not in section:
        return []
    if PLIC not in names:
        return [Mismatch("interrupts", "", f"the peripherals have no {PLIC}")]
    periph = _plic_peripheral(platform)
    if "size" not in periph:
        return [Mismatch("interrupts", "", f"{PLIC} has no size")]
    return _plic_size_problems(
        evaluate(periph["size"])
    ) + _plic_source_problems(platform)


def _plic_size_problems(size: int) -> list[Mismatch]:
    """Confere que a janela do PLIC é potência de dois no seu slot."""
    found: list[Mismatch] = []
    if size < PLIC_MIN_WINDOW or size & (size - 1):
        found.append(
            Mismatch(
                "interrupts",
                "",
                f"{PLIC} size {size:#x} is not a power of two of at least "
                f"{PLIC_MIN_WINDOW:#x}",
            )
        )
    if size > 1 << 28:
        found.append(
            Mismatch(
                "interrupts",
                "",
                f"{PLIC} size {size:#x} exceeds the 256 MiB slot",
            )
        )
    return found


def _plic_source_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere as fontes do PLIC e a largura das prioridades."""
    found: list[Mismatch] = []
    sources = sources_of(platform)
    ids = [i for _, i in sources]
    if len(set(ids)) != len(ids) or len({n for n, _ in sources}) != len(ids):
        found.append(Mismatch("interrupts", "", "source names or ids repeat"))
    if any(not 1 <= i <= PLIC_MAX_SOURCES for i in ids):
        found.append(
            Mismatch(
                "interrupts",
                "",
                f"a source id is outside 1..{PLIC_MAX_SOURCES}",
            )
        )
    bits = _plic_dict(platform).get("priority_bits", 3)
    if not 1 <= int(bits) <= PLIC_MAX_PRIORITY_BITS:
        found.append(
            Mismatch("interrupts", "", "priority_bits is outside 1..32")
        )
    return found


def _plic_peripheral(platform: dict[str, Any]) -> dict[str, Any]:
    """Devolve a entrada de `peripherals` do PLIC.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: Any}
        A entrada chamada `PLIC`.
    """
    return next(p for p in peripheral_list(platform) if p["name"] == PLIC)


def _plic_dict(platform: dict[str, Any]) -> dict[str, Any]:
    """Devolve a seção `interrupts.plic`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: Any}
        A seção; vazia sem ela.
    """
    return dict(platform_dict(platform, "interrupts").get("plic") or {})


def sources_of(platform: dict[str, Any]) -> list[tuple[str, int]]:
    """Lista as fontes ligadas ao PLIC.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of tuple of (str, int)
        `(NAME, id)` na ordem do arquivo, depois uma fonte para cada
        temporizador que o arquivo não nomeia, na ordem de
        `peripherals` (veja
        `riscv_tools.interrupt_map.timers`); vazio sem `sources` e
        `plic`.
    """
    raw: list[dict[str, Any]] = (
        platform_dict(platform, "interrupts").get("sources") or []
    )
    listed = [(str(s["name"]).upper(), int(s["id"])) for s in raw]
    if not has_plic(platform):
        return listed
    named = {name for name, _ in listed}
    waiting = [
        str(item["name"]).upper()
        for item in line_list(platform)
        if str(item["name"]).upper() not in named
    ]
    lines = auto_lines({ident for _, ident in listed}, len(waiting))
    return listed + list(zip(waiting, lines, strict=True))


def has_plic(platform: dict[str, Any]) -> bool:
    """Diz se a plataforma descreve um PLIC.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    bool
        True quando `interrupts` tem `sources` ou `plic`.
    """
    section = platform_dict(platform, "interrupts")
    return "sources" in section or "plic" in section


def _profile_problems(
    generics: dict[str, bool | int] | None,
) -> list[Mismatch]:
    """Confere que o perfil liga as interrupções.

    Parameters
    ----------
    generics : dict of {str: bool or int} or None
        Os genéricos do perfil; sem as chaves (uma plataforma sem
        especificação de perfis) nada é conferido.

    Returns
    -------
    list of Mismatch
        Os problemas achados.
    """
    if generics is None or "priv_m_interrupts" not in generics:
        return []
    if generics["priv_m_interrupts"]:
        return []
    return [
        Mismatch(
            "interrupts",
            "",
            "the profile does not turn on priv_m_interrupts "
            "(the Interrupts extension of `core`)",
        )
    ]


def vhdl_lines(platform: dict[str, Any]) -> str:
    """Escreve as constantes VHDL do tick do CLINT.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    str
        `CLOCK_HZ`, `MTIME_HZ` e `CLINT_TICK_CYCLES`, cada uma precedida
        de uma linha em branco e de um comentário; vazio sem
        `interrupts`.
    """
    if not declared(platform):
        return ""
    clock, mtime = _rates(platform)
    return _clint_lines(clock, mtime) + _plic_lines(platform)


def _plic_lines(platform: dict[str, Any]) -> str:
    """Escreve as constantes VHDL do PLIC e das suas fontes.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    str
        As constantes; vazio sem um PLIC nas interrupções.
    """
    if not has_plic(platform):
        return ""
    sources = sources_of(platform)
    words = evaluate(_plic_peripheral(platform)["size"]) // 4
    width = words.bit_length() - 1
    bits = int(_plic_dict(platform).get("priority_bits", 3))
    lines = (
        "\n\t-- Número de fontes do PLIC (o maior identificador de fonte).\n"
        f"\tconstant PLIC_N_SOURCES     : positive := "
        f"{max([i for _, i in sources] or [1])};\n"
        "\t-- Largura da prioridade e do limiar do PLIC, em bits.\n"
        f"\tconstant PLIC_PRIORITY_BITS : positive := {bits};\n"
        "\t-- Largura do endereço de palavra da janela do PLIC.\n"
        f"\tconstant PLIC_ADDR_WIDTH    : positive := {width};\n"
    )
    for name, ident in sources:
        lines += (
            f"\t-- Identificador da fonte {name} no PLIC.\n"
            f"\tconstant IRQ_{name} : positive := {ident};\n"
        )
    return lines


def _clint_lines(clock: int, mtime: int) -> str:
    """Escreve as constantes VHDL do tick do CLINT.

    Parameters
    ----------
    clock : int
        A taxa do clock do domínio do núcleo, em Hz.
    mtime : int
        A taxa com que o `mtime` conta, em Hz.

    Returns
    -------
    str
        As três constantes.
    """
    return (
        "\n\t-- Frequência do clock do domínio do núcleo e do CLINT, em Hz.\n"
        f"\tconstant CLOCK_HZ          : positive := {clock};\n"
        "\t-- Frequência com que o mtime do CLINT conta, em Hz; é "
        "independente do CSR time.\n"
        f"\tconstant MTIME_HZ          : positive := {mtime};\n"
        "\t-- Ciclos de clock por incremento do mtime (tick_cycles do "
        "CLINT).\n"
        f"\tconstant CLINT_TICK_CYCLES : positive := {clock // mtime};\n"
    )


def runtime_values(
    platform: dict[str, Any], table: dict[str, int]
) -> dict[str, int]:
    """Calcula as macros do header do runtime para o CLINT.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    dict of {str: int}
        `RV32_MSIP`, `RV32_MTIMECMP`, `RV32_MTIME` e `RV32_MTIME_HZ`;
        vazio sem `interrupts`.
    """
    if not declared(platform):
        return {}
    base = table[f"{CLINT}.base"]
    values = {
        "RV32_MSIP": base + MSIP_OFFSET,
        "RV32_MTIMECMP": base + MTIMECMP_OFFSET,
        "RV32_MTIME": base + MTIME_OFFSET,
        "RV32_MTIME_HZ": _rates(platform)[1],
    }
    if has_plic(platform):
        plic = evaluate(_plic_peripheral(platform)["base"])
        values |= {
            "RV32_PLIC_PRIORITY": plic + PLIC_PRIORITY_OFFSET,
            "RV32_PLIC_PENDING": plic + PLIC_PENDING_OFFSET,
            "RV32_PLIC_ENABLE": plic + PLIC_ENABLE_OFFSET,
            "RV32_PLIC_THRESHOLD": plic + PLIC_THRESHOLD_OFFSET,
            "RV32_PLIC_CLAIM": plic + PLIC_CLAIM_OFFSET,
        }
        for name, ident in sources_of(platform):
            values[f"RV32_IRQ_{name}"] = ident
    return values
