"""Os temporizadores de uso geral de uma plataforma, quantos forem.

Um temporizador é uma entrada de `peripherals` com `kind: timer`, com um
nome livre, a própria `base` e a própria janela (`size` de pelo menos 32
bytes, os oito registradores do temporizador):

```yaml
peripherals:
  TIMER0:
    kind: timer
    base: 0x80006000
    size: 64
  TIMER1:
    kind: timer
    base: 0x80006100
    size: 64
```

A entrada chamada `TIMER`, sem `kind`, também é um temporizador, para
que as plataformas com um temporizador sigam funcionando como estão
escritas.

Cada temporizador tem uma fonte de interrupção do PLIC. Uma fonte que
`interrupts.sources` nomeia mantém o número; um temporizador que ela não
nomeia pega o menor número a partir de 5 que nenhuma fonte usa e que não
é uma das linhas fixas do SoC, na ordem de `peripherals`. O número de um
temporizador depende, portanto, só do arquivo, e as fontes dos outros
periféricos nunca mudam.
"""

import re
from typing import Any

from riscv_tools.memory_map.core import (
    Mismatch,
    peripheral_list,
    platform_dict,
)
from riscv_tools.memory_map.kinds import KIND_TIMER, KINDS

# A entrada sem `kind` com este nome é um temporizador.
DEFAULT_TIMER_NAME = "TIMER"
# As linhas do PLIC que o SoC liga por nome, fora a do temporizador:
# UART, UART_JTAG, SWITCHES, KEYS e a memória de instruções.
FIXED_LINES = (1, 2, 3, 4, 6)
FIRST_TIMER_LINE = 5
# Menor janela de um temporizador: oito registradores de uma palavra.
TIMER_MIN_SIZE = 32
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]+)*")


def kind_of(item: dict[str, Any]) -> str | None:
    """Diz o tipo de um periférico.

    Parameters
    ----------
    item : dict of {str: Any}
        Uma entrada de `peripherals`, com o `name`.

    Returns
    -------
    str or None
        O `kind` como escrito; `timer` para a entrada chamada `TIMER`
        que não tem um; None para qualquer outro periférico.
    """
    if "kind" in item:
        return str(item["kind"])
    if str(item["name"]).upper() == DEFAULT_TIMER_NAME:
        return KIND_TIMER
    return None


def timer_list(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista os temporizadores da plataforma, na ordem de `peripherals`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of dict of {str: Any}
        As entradas completadas (veja `peripheral_list`) do tipo
        `timer`.
    """
    return [
        item
        for item in peripheral_list(platform)
        if kind_of(item) == KIND_TIMER
    ]


def soc_timer(platform: dict[str, Any]) -> bool:
    """Diz se a plataforma tem pelo menos um temporizador.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    bool
        True quando uma entrada de `peripherals` é um temporizador.
    """
    return bool(timer_list(platform))


def auto_lines(taken: set[int], count: int) -> list[int]:
    """Escolhe as linhas dos temporizadores que nenhuma fonte nomeia.

    Parameters
    ----------
    taken : set of int
        Os números que as fontes já usam.
    count : int
        Quantas linhas são necessárias.

    Returns
    -------
    list of int
        Os menores números a partir de `FIRST_TIMER_LINE` que não estão
        em `taken` nem em `FIXED_LINES`, em ordem crescente.
    """
    found: list[int] = []
    line = FIRST_TIMER_LINE
    while len(found) < count:
        if line not in taken and line not in FIXED_LINES:
            found.append(line)
        line += 1
    return found


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere os nomes, os tipos e as janelas dos periféricos.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        V-P7 para um tipo que não existe, V-P8 para uma janela de
        temporizador menor que 32 bytes, V-P9 para um nome que não é um
        identificador de VHDL ou que se repete em maiúsculas, e V-P10
        para um temporizador preso a uma linha que o SoC liga a outro
        periférico.
    """
    found: list[Mismatch] = []
    seen: set[str] = set()
    pinned = _pinned(platform)
    for item in peripheral_list(platform):
        name = str(item["name"])
        found += _name_problems(name, seen)
        seen.add(name.upper())
        kind = kind_of(item)
        if "kind" in item and kind not in KINDS:
            found.append(
                _problem(
                    "V-P7", name, f"kind {kind!r} is not one of {list(KINDS)}"
                )
            )
        if kind == KIND_TIMER:
            found += _timer_problems(item, pinned.get(name.upper()))
    return found


def _problem(code: str, name: str, detail: str) -> Mismatch:
    """Escreve um problema de um periférico."""
    return Mismatch("platform", "", f"{code} peripheral {name}: {detail}")


def _name_problems(name: str, seen: set[str]) -> list[Mismatch]:
    """Confere um nome contra os identificadores e os anteriores."""
    found: list[Mismatch] = []
    if not _NAME.fullmatch(name):
        found.append(
            _problem(
                "V-P9",
                name,
                "the name must be letters, digits and single underscores, "
                "starting with a letter (it becomes `<NAME>_BASE` and "
                "`<NAME>_INDEX` in VHDL)",
            )
        )
    if name.upper() in seen:
        found.append(_problem("V-P9", name, "the name repeats in upper case"))
    return found


def _timer_problems(
    item: dict[str, Any], pinned: int | None
) -> list[Mismatch]:
    """Confere a janela e a linha presa de um temporizador."""
    found: list[Mismatch] = []
    name = str(item["name"])
    if int(item.get("size", TIMER_MIN_SIZE)) < TIMER_MIN_SIZE:
        found.append(
            _problem(
                "V-P8",
                name,
                f"a timer needs `size` of at least {TIMER_MIN_SIZE} "
                "bytes, the eight registers",
            )
        )
    if pinned in FIXED_LINES:
        found.append(
            _problem(
                "V-P10",
                name,
                f"the source id {pinned} is a fixed line of the SoC "
                "(UART, UART_JTAG, SWITCHES, KEYS or instruction memory)",
            )
        )
    return found


def _pinned(platform: dict[str, Any]) -> dict[str, int]:
    """Lê os ids de `interrupts.sources`, pelo nome em maiúsculas."""
    section = platform_dict(platform, "interrupts")
    raw: list[dict[str, Any]] = section.get("sources") or []
    return {str(s["name"]).upper(): int(s["id"]) for s in raw}


def table(
    name: str, comment: str, rows: list[str], count: str = "TIMER_COUNT"
) -> str:
    """Escreve uma tabela dos periféricos, um `integer_vector`.

    Parameters
    ----------
    name : str
        A constante.
    comment : str
        O comentário acima dela.
    rows : list of str
        O valor de cada elemento, em ordem.
    count : str
        A constante que guarda o número de elementos.

    Returns
    -------
    str
        A declaração; `others => 0` quando `rows` é vazio.
    """
    body = (
        ",\n".join(f"\t\t{i} => {row}" for i, row in enumerate(rows))
        if rows
        else "\t\tothers => 0"
    )
    return (
        f"\t-- {comment}\n"
        f"\tconstant {name} : integer_vector(0 to {count} - 1) := "
        f"(\n{body}\n\t);\n"
    )


def vhdl_lines(platform: dict[str, Any]) -> str:
    """Escreve as tabelas VHDL dos temporizadores.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    str
        `TIMER_COUNT`, depois `TIMER_INDICES` (o índice de cada
        temporizador em `PERIPH_BASES`) e `TIMER_IRQ_IDS` (a fonte dele
        no PLIC, 0 sem PLIC), cada um precedido de uma linha em branco;
        as tabelas ficam vazias sem temporizadores. Elas leem
        `<NAME>_INDEX` e `IRQ_<NAME>` das linhas acima, então vêm depois
        das constantes de interrupção.
    """
    names = [str(item["name"]).upper() for item in timer_list(platform)]
    section = platform_dict(platform, "interrupts")
    wired = "sources" in section or "plic" in section
    lines = (
        "\n\t-- Número de temporizadores de uso geral do mapa (`kind: "
        "timer`), o tamanho das tabelas abaixo.\n"
        f"\tconstant TIMER_COUNT : natural := {len(names)};\n"
    )
    lines += table(
        "TIMER_INDICES",
        "Índice de cada temporizador nas tabelas PERIPH_BASES e "
        "PERIPH_MASKS, na ordem de `peripherals`.",
        [f"{name}_INDEX" for name in names],
    )
    return lines + table(
        "TIMER_IRQ_IDS",
        "Fonte do PLIC de cada temporizador, na mesma ordem (zero sem PLIC).",
        [f"IRQ_{name}" if wired else "0" for name in names],
    )
