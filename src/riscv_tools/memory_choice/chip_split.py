"""Divide um chip de memória entre as duas memórias de uma plataforma.

Um chip (hoje a SDRAM) pode ter o segmento de instruções e o de dados
ao mesmo tempo. A plataforma diz onde cada segmento começa dentro do
chip com `offset` (em bytes), então a divisão é a que a plataforma
quiser (32 MiB e 32 MiB, 16 MiB e 48 MiB, 48 MiB e 16 MiB ou outra), e
nada aqui fixa um tamanho ou um bit.

```yaml
memory:
  instructions:
    - {type: sdram, base: 0x00001000, size: 0x1FFF000, offset: 0x1000,
       on_bus: true}
  data:
    - {type: sdram, base: 0x40000000, size: 32M, offset: 32M,
       on_bus: true}
```

O núcleo endereça um segmento pelo endereço `A` do SoC em `[base, base +
size)`, e o chip por `offset + (A - base)`. O topo transforma o primeiro
no segundo sem uma subtração sempre que pode.

1. `low_bits` é o menor `w` tal que o segmento não cruza um múltiplo de
   `2**w` no endereço do SoC, então os `w` bits baixos de `A` percorrem
   o segmento.
2. Quando `offset - (base mod 2**w)` é múltiplo de `2**w`, os bits do
   endereço do chip acima de `w` são uma constante (`fixed_high`), e o
   endereço é a concatenação dessa constante com os `w` bits baixos.
   Isso não custa lógica.
3. Caso contrário, o endereço do chip são os `w` bits baixos mais a
   constante `delta`, um somador de constante (`aligned` é falso).

Um segmento sem `offset` mantém o endereço do SoC como ele é, como
antes.
"""

from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.memory_map.core import Mismatch, platform_dict, platform_list
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.layout import DATA, INSTR
from riscv_tools.memory_map.parts import (
    data_parts,
    data_sdram_part,
    sdram_part,
)

# Dispositivo que aceita o campo `offset`.
OFFSET_DEVICE = "sdram"
# O deslocamento e o tamanho da região são múltiplos de uma página.
PAGE = 4096
_SIDES = (("instr", INSTR, "instructions"), ("data", DATA, "data"))


@dataclass(frozen=True)
class ChipWindow:
    """Onde uma região fica dentro do chip dela.

    Parameters
    ----------
    name : str
        A região (`INSTR` ou `DATA`).
    base : int
        O primeiro endereço da região no SoC.
    size : int
        Os bytes da região.
    offset : int
        O byte do chip onde a região começa.
    low_bits : int
        A largura da parte baixa do endereço do SoC que percorre a
        região.
    delta : int
        `offset - (base mod 2**low_bits)`, a constante que transforma a
        parte baixa do endereço do SoC no endereço do chip (negativa
        quando a região começa acima do seu deslocamento).
    """

    name: str
    base: int
    size: int
    offset: int
    low_bits: int
    delta: int

    @property
    def aligned(self) -> bool:
        """Diz se o endereço do chip dispensa somador.

        Returns
        -------
        bool
            True quando `delta` é um múltiplo não negativo de
            `2**low_bits`.
        """
        return self.delta >= 0 and self.delta % (1 << self.low_bits) == 0

    @property
    def fixed_high(self) -> int:
        """Devolve a constante dos bits do chip acima dos bits baixos.

        Returns
        -------
        int
            `delta >> low_bits` quando `aligned`, senão 0.
        """
        return self.delta >> self.low_bits if self.aligned else 0

    @property
    def end(self) -> int:
        """Devolve o primeiro byte do chip depois da região.

        Returns
        -------
        int
            `offset + size`.
        """
        return self.offset + self.size


def low_bits(base: int, size: int) -> int:
    """Acha a parte baixa mais estreita que percorre sem dar a volta.

    Parameters
    ----------
    base : int
        O primeiro endereço no SoC.
    size : int
        Os bytes.

    Returns
    -------
    int
        O menor `w` com `(base mod 2**w) + size <= 2**w`.
    """
    bits = max(size - 1, 1).bit_length()
    while (base % (1 << bits)) + size > 1 << bits:
        bits += 1
    return bits


def _device(platform: dict[str, Any], key: str) -> str | None:
    """Lê o dispositivo por trás de `instr` ou `data`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    key : str
        `instr` ou `data`.

    Returns
    -------
    str or None
        O `device` de `memory.<key>`; None sem ele. Com várias memórias
        de um lado, a chave dele é `sdram` quando uma delas é.
    """
    part = sdram_part if key == "instr" else data_sdram_part
    if part(platform) is not None:
        return OFFSET_DEVICE
    entry = platform_dict(platform, "memory").get(key)
    if not isinstance(entry, dict):
        return None
    device = cast("dict[str, Any]", entry).get("device")
    return None if device is None else str(device)


def _declared(
    platform: dict[str, Any],
) -> list[tuple[str, str, int, int, Any]]:
    """Lista as regiões que escrevem `offset`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of tuple
        Para cada região com `offset`, a chave (`instr` ou `data`), o
        nome da região, a base, o tamanho e o deslocamento cru.
    """
    regions = {str(r["name"]): r for r in platform_list(platform, "regions")}
    found: list[tuple[str, str, int, int, Any]] = []
    for key, name, _ in _SIDES:
        region = regions.get(name)
        # A divisão da SRAM é de `riscv_tools.memory_choice.sram_split`.
        if _device(platform, key) == "sram":
            continue
        if region is not None and "offset" in region:
            found.append(
                (
                    key,
                    name,
                    evaluate(region["base"]),
                    evaluate(region["size"]),
                    region["offset"],
                )
            )
    # Entre várias memórias de um lado, a janela é a do segmento da
    # SDRAM, e o envelope não tem `offset`.
    for key, name, part in (
        ("instr", INSTR, sdram_part(platform)),
        ("data", DATA, data_sdram_part(platform)),
    ):
        if part is not None and part.offset is not None:
            found.append((key, name, part.base, part.size, part.offset))
    return found


def windows(platform: dict[str, Any]) -> dict[str, ChipWindow]:
    """Devolve a janela no chip de cada região que escreve `offset`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, já conferida por `problems`.

    Returns
    -------
    dict of {str: ChipWindow}
        Indexado pelo nome da região (`INSTR`, `DATA`); uma região sem
        `offset` não aparece.
    """
    out: dict[str, ChipWindow] = {}
    for _, name, base, size, raw in _declared(platform):
        offset = evaluate(raw)
        low = low_bits(base, size)
        out[name] = ChipWindow(
            name, base, size, offset, low, offset - base % (1 << low)
        )
    return out


def _offset_problems(
    platform: dict[str, Any], key: str, name: str, size: int, raw: Any
) -> list[Mismatch]:
    """Confere o `offset` de uma região.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    key : str
        `instr` ou `data`.
    name : str
        A região.
    size : int
        Os bytes da região.
    raw : Any
        O deslocamento como escrito.

    Returns
    -------
    list of Mismatch
        Os problemas só deste deslocamento.
    """
    where = f"memory {name}.offset"
    if _device(platform, key) != OFFSET_DEVICE:
        return [
            Mismatch("memory", "", f"{where} is only valid with type sdram")
        ]
    try:
        offset = evaluate(raw)
    except (ValueError, TypeError) as error:
        return [Mismatch("memory", "", f"{where} is not a number ({error})")]
    found: list[Mismatch] = []
    if offset < 0 or offset % PAGE or size % PAGE:
        found.append(
            Mismatch(
                "memory",
                "",
                f"{where} ({offset:#x}) and the size of {name} "
                f"({size:#x}) must be multiples of {PAGE} bytes",
            )
        )
    return found


def _sharing_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere duas regiões que ficam no mesmo chip.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um `offset` ausente em uma das duas regiões e uma sobreposição
        dos dois intervalos do chip.
    """
    devices = [_device(platform, key) for key, _, _ in _SIDES]
    # Várias memórias de dados sem SDRAM não dividem o chip.
    if data_parts(platform) and data_sdram_part(platform) is None:
        return []
    if devices != [OFFSET_DEVICE, OFFSET_DEVICE]:
        return []
    given = {name: raw for _, name, _, _, raw in _declared(platform)}
    missing = [name for _, name, _ in _SIDES if name not in given]
    if missing:
        return [
            Mismatch(
                "memory",
                "",
                f"{INSTR} and {DATA} share the sdram chip, so "
                f"{missing[0]} needs an offset (and so does the other)",
            )
        ]
    ranges = sorted(
        (w.offset, w.end, w.name) for w in windows(platform).values()
    )
    if ranges[0][1] > ranges[1][0]:
        return [
            Mismatch(
                "memory",
                "",
                f"{ranges[0][2]} [{ranges[0][0]:#x}, {ranges[0][1]:#x}) "
                f"overlaps {ranges[1][2]} [{ranges[1][0]:#x}, "
                f"{ranges[1][1]:#x}) in the chip",
            )
        ]
    return []


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere o `offset` dos segmentos de uma plataforma.

    A soma dos segmentos contra a capacidade do chip é uma regra da
    placa (V10 e V2), porque só a placa conhece o chip.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um por deslocamento inválido e um por par de regiões que se
        sobrepõem ou a que falta o deslocamento.
    """
    found: list[Mismatch] = []
    for key, name, _, size, raw in _declared(platform):
        found += _offset_problems(platform, key, name, size, raw)
    return found or _sharing_problems(platform)
