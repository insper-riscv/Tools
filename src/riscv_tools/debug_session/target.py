"""O que uma sessão de depuração precisa saber da plataforma.

O `-march`, os níveis de privilégio e o mapa de memória vêm do mesmo
YAML que a compilação e a simulação leem, então nada é escrito duas
vezes.
"""

from dataclasses import dataclass
from pathlib import Path

from riscv_tools.core_map.march import (
    extension_names,
    march_of,
    platform_core,
)
from riscv_tools.memory_map.core import (
    load_platform,
    peripheral_list,
    platform_list,
)
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides

#: Bytes, a partir do endereço 0, que o Debug Module do Spike ocupa.
SPIKE_DEBUG_BYTES = 0x1000
_PAGE = 0x1000


@dataclass(frozen=True)
class Region:
    """Um trecho de endereços da plataforma.

    Attributes
    ----------
    base : int
        O primeiro endereço.
    size : int
        O tamanho em bytes.
    """

    base: int
    size: int

    @property
    def end(self) -> int:
        """O primeiro endereço depois da região."""
        return self.base + self.size


@dataclass(frozen=True)
class DebugTarget:
    """A plataforma como o depurador e o simulador de referência a veem.

    Attributes
    ----------
    march : str
        O `-march` do núcleo.
    privileges : str
        O `--priv` do Spike, `m` ou `mu`.
    memories : tuple of Region
        As regiões de memória do mapa.
    peripherals : tuple of Region
        As janelas dos periféricos.
    clint : Region or None
        A janela do CLINT, None sem um.
    """

    march: str
    privileges: str
    memories: tuple[Region, ...]
    peripherals: tuple[Region, ...]
    clint: Region | None = None


def from_platform(
    platform_file: Path, overrides: RunOverrides = NO_OVERRIDES
) -> DebugTarget:
    """Lê de uma plataforma o alvo da depuração.

    Parameters
    ----------
    platform_file : Path
        O YAML da plataforma.
    overrides : RunOverrides, optional
        As opções globais da linha de comando (`--profile`, `--memory`).

    Returns
    -------
    DebugTarget
        O `-march`, os privilégios e o mapa.
    """
    platform = load_platform(platform_file, overrides)
    core = platform_core(platform)
    memories = tuple(
        Region(evaluate(item["base"]), evaluate(item["size"]))
        for item in platform_list(platform, "regions")
    )
    listed = peripheral_list(platform)
    peripherals = tuple(
        Region(evaluate(item["base"]), evaluate(item["size"]))
        for item in listed
    )
    clint = next(
        (
            window
            for item, window in zip(listed, peripherals, strict=True)
            if str(item["name"]) == "CLINT"
        ),
        None,
    )
    return DebugTarget(
        march=march_of(core),
        privileges="mu" if "u" in extension_names(core) else "m",
        memories=memories,
        peripherals=peripherals,
        clint=clint,
    )


def _above_the_debug_module(region: Region) -> bool:
    """Diz se a região tem bytes depois do Debug Module do Spike."""
    return region.size > 0 and region.end > SPIKE_DEBUG_BYTES


def spike_regions(memories: tuple[Region, ...]) -> list[tuple[int, int]]:
    """Dá o `-m` de um Spike com depuração a partir das regiões.

    O Spike quer páginas inteiras de 4 KiB que não se sobreponham. Uma
    região toda abaixo de `SPIKE_DEBUG_BYTES` (a memória de boot das
    plataformas) fica de fora, porque ali está o Debug Module do Spike;
    o programa começa na entrada do ELF e não precisa dela.

    Parameters
    ----------
    memories : tuple of Region
        As regiões de memória da plataforma.

    Returns
    -------
    list of (int, int)
        A base e o tamanho de cada trecho, em ordem de endereço.

    Raises
    ------
    ValueError
        Uma região começa abaixo de `SPIKE_DEBUG_BYTES` e passa dele,
        então não pode ficar de fora, ou não sobra memória nenhuma.
    """
    spans: list[tuple[int, int]] = []
    used = [region for region in memories if _above_the_debug_module(region)]
    if not used:
        raise ValueError(
            "no memory above the debug module of Spike; debug this platform "
            "on the simulated JTAG (--target remote-bitbang)"
        )
    for region in sorted(used, key=lambda item: item.base):
        if region.base < SPIKE_DEBUG_BYTES:
            raise ValueError(
                f"the memory at {region.base:#x} overlaps the debug module "
                f"of Spike (0 to {SPIKE_DEBUG_BYTES - 1:#x}); debug this "
                "platform on the simulated JTAG (--target remote-bitbang)"
            )
        low = region.base - region.base % _PAGE
        high = region.end + (-region.end) % _PAGE
        if spans and low <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(high, spans[-1][1]))
        else:
            spans.append((low, high))
    return [(low, high - low) for low, high in spans]
