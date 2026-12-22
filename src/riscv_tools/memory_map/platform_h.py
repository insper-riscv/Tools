"""O `rv32_platform.h` dos programas de teste, a partir da plataforma.

O header dá o mapa de memória como números `#define` simples, para que
programas em assembly (`.S`) e em C o usem do mesmo jeito, e as macros
que terminam um teste em assembly. Ele é pedido em `generate`:

```yaml
generate:
  platform_h:
    path: tools/riscv_build/include-demo/rv32_platform.h
```

Os números vêm da plataforma, então nenhuma cópia é digitada à mão. São
eles a memória de dados e as palavras do hospedeiro (`RV_DATA_BASE`,
`RV_DATA_END`, `RV32_STDOUT_BASE`, `RV32_TOHOST`), a base de cada
periférico (`RV32_<NAME>_BASE`) e de cada grupo de um bloco do GPIO ou
do display (`RV32_<NAME>_G<k>_BASE`), os bancos da memória de instruções
e os ticks do `mtime`.
"""

import re
from typing import Any

from riscv_tools.flash_image import MAGIC
from riscv_tools.interrupt_map import interrupts
from riscv_tools.memory_choice import chip_split
from riscv_tools.memory_map.core import peripheral_list
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.groups import GROUP_BYTES
from riscv_tools.memory_map.kinds import is_group_block
from riscv_tools.memory_map.parts import loose_parts

_HEAD = """\
/* O mapa de memória da plataforma {platform}, como números simples que um
 * programa em assembly usa tanto quanto um em C. Gerado por
 * `riscv-tools generate-memory-map` a partir de {source}; não edite à mão.
 *
 * Os números ficam em #define (e não em constexpr ou enum) porque o assembly
 * (.S) inclui este arquivo e só o pré-processador os enxerga. */
#ifndef RV32_PLATFORM_H
#define RV32_PLATFORM_H

"""
_TAIL = """\

#ifdef __ASSEMBLER__
/* Como um teste em assembly termina, com os nomes do modelo do
 * riscv-arch-test. tohost = 1 é aprovação, (código << 1) | 1 é falha com
 * esse código. Altera t0 e t1. */
#define RVMODEL_HALT_PASS \\
    li   t0, RV32_TOHOST; \\
    li   t1, 1; \\
    sw   t1, 0(t0); \\
    sw   x0, 4(t0); \\
    tail rv32_wait_restart
#define RVMODEL_HALT_FAIL(code) \\
    li   t0, RV32_TOHOST; \\
    li   t1, ((code) << 1) | 1; \\
    sw   t1, 0(t0); \\
    sw   x0, 4(t0); \\
    tail rv32_wait_restart
#endif

#endif
"""
_BANK = re.compile(r"^BANK_([A-Z0-9]+)\.base$")


def _define(name: str, value: int, comment: str = "") -> str:
    """Escreve uma linha `#define`.

    Parameters
    ----------
    name : str
        A macro.
    value : int
        O número, escrito em hexadecimal com 8 dígitos.
    comment : str, optional
        O que o número é.

    Returns
    -------
    str
        A linha, com o comentário depois quando há um.
    """
    text = f"#define {name} 0x{value:08X}"
    return f"{text}   /* {comment} */" if comment else text


def _loose_lines(platform: dict[str, Any]) -> list[str]:
    """Escreve as memórias de dados que a do programa deixa de fora.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of str
        `RV32_DATA<n>_BASE` e `RV32_DATA<n>_SIZE` para cada memória de
        dados fora do trecho contíguo que guarda a pilha (`n` é a
        posição dela em `memory.data`); vazio quando as memórias de
        dados formam um só trecho.
    """
    lines: list[str] = []
    for part in loose_parts(platform):
        name = f"RV32_DATA{part.index}"
        lines += [
            _define(f"{name}_BASE", part.base, f"data memory {part.index}"),
            _define(f"{name}_SIZE", part.size),
        ]
    return lines


def _peripheral_lines(platform: dict[str, Any]) -> list[str]:
    """Escreve as bases dos periféricos e dos grupos deles.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of str
        `RV32_<NAME>_BASE` de cada periférico, depois o
        `RV32_<NAME>_G<k>_BASE` de cada grupo de um bloco do GPIO ou do
        display.
    """
    lines: list[str] = []
    for periph in peripheral_list(platform):
        name = str(periph["name"]).upper()
        base = int(evaluate(periph["base"]))
        lines.append(_define(f"RV32_{name}_BASE", base))
        if is_group_block(periph):
            groups = int(periph["size"]) // GROUP_BYTES
            lines.extend(
                _define(f"RV32_{name}_G{k}_BASE", base + GROUP_BYTES * k)
                for k in range(groups)
            )
    return lines


def _bank_lines(table: dict[str, int]) -> list[str]:
    """Escreve os bancos da memória de instruções.

    Parameters
    ----------
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    list of str
        O número mágico e, para cada banco, a base e o tamanho; vazio
        sem bancos.
    """
    banks = sorted(m[1] for key in table if (m := _BANK.match(key)))
    if not banks:
        return []
    lines = ["", _define("RV32_IMAGE_MAGIC", MAGIC)]
    for bank in banks:
        lines.append(
            _define(f"RV32_BANK_{bank}_BASE", table[f"BANK_{bank}.base"])
        )
        lines.append(
            _define(f"RV32_BANK_{bank}_SIZE", table[f"BANK_{bank}.size"])
        )
    return lines


def _chip_lines(platform: dict[str, Any], table: dict[str, int]) -> list[str]:
    """Escreve o lugar de cada região no chip dela.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    list of str
        Para cada região que escreve `offset`, o byte do chip, a largura
        dos bits baixos e a constante dos bits altos (o hospedeiro monta
        a tabela de janelas com eles), e a janela da memória de
        instruções em KiB; vazio quando nenhuma região escreve `offset`.
    """
    found = chip_split.windows(platform)
    if not found:
        return []
    lines = [""]
    for name, window in found.items():
        lines += [
            _define(f"RV_{name}_CHIP_OFFSET", window.offset),
            _define(f"RV_{name}_CHIP_LOW_BITS", window.low_bits),
            _define(f"RV_{name}_CHIP_HIGH", window.fixed_high),
        ]
    if "INSTR" in found:
        kib = -(-table["INSTR.size"] // 1024)
        lines.append(_define("RV_INSTR_WINDOW_KIB", kib))
    return lines


def render_platform_h(
    platform: dict[str, Any], table: dict[str, int], source: str
) -> str:
    """Gera o header dos programas de teste.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    table : dict of {str: int}
        Os símbolos do mapa.
    source : str
        O arquivo da plataforma, para o cabeçalho.

    Returns
    -------
    str
        O arquivo.
    """
    lines = [
        _define("RV_DATA_BASE", table["DATA.base"], "primeiro byte da RAM"),
        _define("RV_DATA_END", table["DATA.end"], "um após o último byte"),
    ]
    for word, macro in (
        ("stdout.base", "RV32_STDOUT_BASE"),
        ("tohost.base", "RV32_TOHOST"),
    ):
        if word in table:
            lines.append(_define(macro, table[word]))
    lines += _loose_lines(platform)
    lines += _chip_lines(platform, table)
    lines += ["", *_peripheral_lines(platform), *_bank_lines(table)]
    if interrupts.declared(platform):
        tick = interrupts.tick_cycles(platform)
        lines += ["", f"#define RV32_TICK_CYCLES {tick}"]
    head = _HEAD.format(platform=platform.get("platform", ""), source=source)
    return head + "\n".join(lines) + "\n" + _TAIL
