"""Os periféricos externos de uma plataforma, os do `Peripherals`.

Uma entrada de `peripherals` cujo `kind` é um de `kinds.EXTERNAL` é um
periférico que o topo gerado da placa instancia ao lado do SoC e liga
aos pinos de um papel da placa:

```yaml
peripherals:
  KBD:
    kind: ps2
    device: keyboard         # ou mouse
    base: 0x80007000
  MOUSE:
    kind: ps2
    device: mouse
    base: 0x80007100
  SD:
    kind: sd_spi
    base: 0x80008000
    need: optional           # omitido, com aviso, sem pinos
```

`size` é opcional e por padrão são os registradores da entidade (os bits
de endereço de palavra que ela decodifica). `instance` escolhe a
instância do papel da placa, e por padrão cada periférico de um papel
pega a próxima, na ordem de `peripherals`. `need: optional` permite que
a placa não tenha o papel, e o periférico fica então de fora do topo.

Uma entidade com linha de interrupção ganha uma fonte do PLIC como um
temporizador (veja `riscv_tools.interrupt_map.timers`).
"""

from typing import Any

from riscv_tools.interrupt_map.timers import FIXED_LINES, table, timer_list
from riscv_tools.memory_map import kinds
from riscv_tools.memory_map.board_gpio import board_gpio_list, io_block_list
from riscv_tools.memory_map.core import (
    Mismatch,
    peripheral_list,
    platform_dict,
)
from riscv_tools.memory_map.kinds import ExternalKind, external_of


def external_list(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista os periféricos externos, na ordem de `peripherals`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of dict of {str: Any}
        As entradas completadas (veja `peripheral_list`) dos tipos
        externos.
    """
    return [
        item
        for item in peripheral_list(platform)
        if external_of(item) is not None
    ]


def line_list(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista os periféricos que pegam uma linha do PLIC por padrão.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of dict of {str: Any}
        Os temporizadores e os periféricos externos cuja entidade tem
        linha de interrupção, na ordem de `peripherals`.
    """
    timers = {str(item["name"]) for item in timer_list(platform)}
    return [
        item
        for item in peripheral_list(platform)
        if str(item["name"]) in timers or _has_irq(item)
    ]


def _has_irq(item: dict[str, Any]) -> bool:
    """Diz se um periférico externo tem linha de interrupção.

    Parameters
    ----------
    item : dict of {str: Any}
        Um periférico externo.

    Returns
    -------
    bool
        True quando o tipo tem uma.
    """
    kind = external_of(item)
    return kind is not None and kind.irq


def instances(platform: dict[str, Any]) -> dict[str, int]:
    """Devolve a instância do papel da placa que cada periférico usa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: int}
        Por nome, o `instance` quando escrito, senão o menor número do
        papel que nenhum periférico anterior do papel pegou. Os
        periféricos com `pins` pegam o deles depois dos outros, para que
        uma cópia da placa vá primeiro para quem não tem outros pinos.
    """
    taken: dict[str, set[int]] = {}
    found: dict[str, int] = {}
    items = external_list(platform)
    for item in items:
        kind = kinds.EXTERNAL[str(item["kind"])]
        if "instance" in item:
            taken.setdefault(kind.role, set()).add(int(item["instance"]))
    for item in sorted(items, key=lambda i: "pins" in i):
        kind = kinds.EXTERNAL[str(item["kind"])]
        used = taken.setdefault(kind.role, set())
        if "instance" in item:
            found[str(item["name"])] = int(item["instance"])
            continue
        number = 0
        while number in used:
            number += 1
        used.add(number)
        found[str(item["name"])] = number
    return found


def _problem(code: str, name: str, detail: str) -> Mismatch:
    """Escreve um problema de um periférico externo."""
    return Mismatch("platform", "", f"{code} peripheral {name}: {detail}")


def _variant_problems(
    item: dict[str, Any], kind: ExternalKind
) -> list[Mismatch]:
    """Confere o campo que escolhe a entidade e a janela."""
    name = str(item["name"])
    variant = kind.variant(item)
    field_name = kind.variant_field
    if variant is None:
        found = [] if field_name not in item else list(kind.variants)
        detail = (
            f"`{field_name}` is required, one of {list(kind.variants)}"
            if field_name not in item
            else f"`{field_name}` must be one of {found}"
        )
        return [_problem("V-P12", name, detail)]
    if int(item.get("size", 0)) < variant.window:
        return [
            _problem(
                "V-P11",
                name,
                f"{kind.name} needs `size` of at least {variant.window} "
                f"bytes, the registers of {variant.entity}",
            )
        ]
    return []


def _instance_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere que dois periféricos não pegam a mesma instância."""
    seen: dict[tuple[str, int], str] = {}
    found: list[Mismatch] = []
    for name, number in instances(platform).items():
        role = _role_of(platform, name)
        if (role, number) in seen:
            found.append(
                _problem(
                    "V-P13",
                    name,
                    f"instance {number} of the role {role} is also taken "
                    f"by {seen[(role, number)]}",
                )
            )
        seen[(role, number)] = name
    return found


def _role_of(platform: dict[str, Any], name: str) -> str:
    """Dá o papel da placa de um periférico externo pelo nome."""
    for item in external_list(platform):
        if str(item["name"]) == name:
            return kinds.EXTERNAL[str(item["kind"])].role
    return ""


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere os periféricos externos da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        V-P11 para uma janela menor que os registradores da entidade,
        V-P12 para um `device` ou `chip` ausente ou desconhecido, V-P13
        para dois periféricos em uma mesma instância de um papel da
        placa e V-P10 para uma fonte presa a uma linha fixa do SoC.
    """
    found: list[Mismatch] = []
    section = platform_dict(platform, "interrupts")
    raw: list[dict[str, Any]] = section.get("sources") or []
    pinned = {str(s["name"]).upper(): int(s["id"]) for s in raw}
    for item in external_list(platform):
        kind = kinds.EXTERNAL[str(item["kind"])]
        found += _variant_problems(item, kind)
        line = pinned.get(str(item["name"]).upper())
        if kind.irq and line in FIXED_LINES:
            found.append(
                _problem(
                    "V-P10",
                    str(item["name"]),
                    f"the source id {line} is a fixed line of the SoC "
                    "(UART, UART_JTAG, SWITCHES, KEYS or instruction memory)",
                )
            )
    return found + _instance_problems(platform)


def vhdl_lines(platform: dict[str, Any]) -> str:
    """Escreve as tabelas VHDL dos periféricos externos.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    str
        Vazia sem periféricos externos. Senão `EXT_COUNT`, `EXT_INDICES`
        (o índice de cada um em `PERIPH_BASES`), `EXT_IRQ_IDS` (a fonte
        dele no PLIC, 0 sem linha ou sem PLIC) e `<NAME>_EXT_POS`, a
        posição de cada um nas tabelas. Elas leem `<NAME>_INDEX` e
        `IRQ_<NAME>`, então vêm depois das constantes de interrupção.
    """
    items = (
        external_list(platform)
        + board_gpio_list(platform)
        + io_block_list(platform)
    )
    if not items:
        return ""
    section = platform_dict(platform, "interrupts")
    wired = "sources" in section or "plic" in section
    names = [str(item["name"]).upper() for item in items]
    lines = (
        "\n\t-- Número de periféricos externos do mapa (`kind` de "
        "`Peripherals`), o tamanho das tabelas abaixo.\n"
        f"\tconstant EXT_COUNT : natural := {len(names)};\n"
    )
    lines += table(
        "EXT_INDICES",
        "Índice de cada periférico externo nas tabelas PERIPH_BASES e "
        "PERIPH_MASKS, na ordem de `peripherals`.",
        [f"{name}_INDEX" for name in names],
        "EXT_COUNT",
    )
    lines += table(
        "EXT_IRQ_IDS",
        "Fonte do PLIC de cada periférico externo, na mesma ordem "
        "(zero sem linha ou sem PLIC).",
        [
            f"IRQ_{name}" if wired and _has_irq(item) else "0"
            for name, item in zip(names, items, strict=True)
        ],
        "EXT_COUNT",
    )
    for position, name in enumerate(names):
        lines += (
            f"\t-- Posição de {name} nas tabelas EXT_*.\n"
            f"\tconstant {name}_EXT_POS : natural := {position};\n"
        )
    return lines
