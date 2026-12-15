"""The `rv32_platform.h` of the test programs, from the platform.

The header gives the memory map as plain `#define` numbers, so assembly
(`.S`) and C programs use it alike, and the macros that end an assembly
test. It is asked under `generate`:

```yaml
generate:
  platform_h:
    path: tools/riscv_build/include-demo/rv32_platform.h
```

The numbers come from the platform, so no copy is typed by hand: the
data memory and the host words (`RV_DATA_BASE`, `RV_DATA_END`,
`RV32_STDOUT_BASE`, `RV32_TOHOST`), the base of each peripheral
(`RV32_<NAME>_BASE`) and of each group of a block of the GPIO or of the
display (`RV32_<NAME>_G<k>_BASE`), the banks of the instruction memory
and the ticks of the `mtime`.
"""

import re
from typing import Any

from riscv_tools.flash_image import MAGIC
from riscv_tools.memory_map import chip_split, interrupts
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
    """Write one `#define` line.

    Parameters
    ----------
    name : str
        The macro.
    value : int
        The number, written in hexadecimal with 8 digits.
    comment : str, optional
        What the number is.

    Returns
    -------
    str
        The line, with the comment after it when there is one.
    """
    text = f"#define {name} 0x{value:08X}"
    return f"{text}   /* {comment} */" if comment else text


def _loose_lines(platform: dict[str, Any]) -> list[str]:
    """Write the data memories that the program data memory leaves out.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of str
        `RV32_DATA<n>_BASE` and `RV32_DATA<n>_SIZE` for each data
        memory outside the run that holds the stack (`n` is its
        position in `memory.data`); empty when the data memories form
        one run.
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
    """Write the bases of the peripherals and of their groups.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.

    Returns
    -------
    list of str
        `RV32_<NAME>_BASE` of each peripheral, then the
        `RV32_<NAME>_G<k>_BASE` of each group of a block of the GPIO or
        of the display.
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
    """Write the banks of the instruction memory.

    Parameters
    ----------
    table : dict of {str: int}
        The symbols of the map.

    Returns
    -------
    list of str
        The magic number and, for each bank, its base and size; empty
        without banks.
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
    """Write the place of each region in its chip.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    table : dict of {str: int}
        The symbols of the map.

    Returns
    -------
    list of str
        For each region that writes `offset`, the byte of the chip, the
        width of the low bits and the constant of the high bits (the
        host builds its window table from them), and the window of the
        memória de instruções in KiB; empty when no region writes
        `offset`.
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
    """Render the header of the test programs.

    Parameters
    ----------
    platform : dict of {str: Any}
        The loaded platform.
    table : dict of {str: int}
        The symbols of the map.
    source : str
        The platform file, for the header.

    Returns
    -------
    str
        The file.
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
