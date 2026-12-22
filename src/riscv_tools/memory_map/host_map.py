"""Diz onde o hospedeiro alcança cada memória pela JTAG.

A configuração derivada de uma plataforma ganha, quando precisa:

- `data_segments`, com várias memórias de dados ou com os dados na SRAM
  dividida: cada memória, a faixa dela e o caminho até ela. A SDRAM e a
  SRAM são alcançadas pela porta de depuração, cada uma no seu índice de
  instância, e a emulada é uma instância do editor de memória, pelo
  nome; a emulada em lógica (`storage: lut`) não tem caminho;
- `sram_code`, com instruções na SRAM: a faixa delas no mapa e o byte do
  chip onde começam, por onde o programa é gravado.
"""

from typing import Any

from riscv_tools.memory_choice import chip_split, sram_split
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.layout import DATA
from riscv_tools.memory_map.parts import Part, data_parts

# Índices de instância das portas de depuração nos topos gerados.
SDRAM_INSTANCE = 3
SRAM_INSTANCE = 4
# O nome de instância de cada bloco emulado entre várias memórias.
EMULATED_NAME = "RM{index}"


def _data_segment(platform: dict[str, Any], part: Part) -> dict[str, Any]:
    """Descreve o caminho até uma das várias memórias de dados."""
    entry: dict[str, Any] = {"base": part.base, "size": part.size}
    if part.kind == "sdram":
        window = chip_split.windows(platform).get(DATA)
        offset = 0 if window is None else window.offset
        return entry | {
            "backend": "sdram_debug",
            "instance": SDRAM_INSTANCE,
            "chip_word": offset // 4,
        }
    if part.kind == "sram":
        offset = 0 if part.offset is None else evaluate(part.offset)
        return entry | {
            "backend": "sdram_debug",
            "instance": SRAM_INSTANCE,
            "chip_word": offset // 4,
        }
    if part.storage == "lut":
        # A memória em lógica não tem instância no editor.
        return entry | {"backend": "lut"}
    return entry | {
        "backend": "ismce",
        "name": EMULATED_NAME.format(index=part.index),
    }


def _data_segments(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista as memórias de dados que o hospedeiro lê por partes."""
    listed = data_parts(platform)
    if listed:
        return [_data_segment(platform, part) for part in listed]
    use = sram_split.uses(platform).get("data")
    if use is None:
        return []
    return [
        {
            "base": use.base,
            "size": use.size,
            "backend": "sdram_debug",
            "instance": SRAM_INSTANCE,
            "chip_word": use.offset // 4,
        }
    ]


def memory_keys(platform: dict[str, Any]) -> dict[str, Any]:
    """Dá as chaves de `memory` que dizem como o hospedeiro chega lá.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    dict of {str: Any}
        `data_segments` e `sram_code`, só as que a plataforma precisa.
    """
    found: dict[str, Any] = {}
    segments = _data_segments(platform)
    if segments:
        found["data_segments"] = segments
    code = sram_split.uses(platform).get("instr")
    if code is not None:
        found["sram_code"] = {
            "base": code.base,
            "size": code.size,
            "offset": code.offset,
            "instance": SRAM_INSTANCE,
        }
    return found
