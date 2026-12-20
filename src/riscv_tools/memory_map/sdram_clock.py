"""Os clocks de uma plataforma que o mapa de memória usa nas conversões.

Uma plataforma diz em `clocks` a velocidade dos seus clocks (o PLL, o
`.sdc` e o pacote VHDL são todos gerados deste único lugar), assim:

```yaml
clocks:
  core: {mhz: 76.923077, phase_ps: 7500}  # clock do core
  mem:  {mhz: 100}                        # controlador da SDRAM
```

O pacote VHDL recebe de `clocks.mem` as constantes `SDRAM_CLOCK_HZ` e
`SDRAM_TCK_PS` (o período com que o controlador e o modelo do chip
convertem os tempos do chip), e as checagens da plataforma podem nomear
`CLOCKS.mem_mhz`, `CLOCKS.mem_tck_ps`, `CLOCKS.core_mhz` e
`CLOCKS.core_phase_ps`. A fase do clock do pino `DRAM_CLK` é da placa, e
não da plataforma (`memories.sdram.clk_phase_ps` do `board.yaml`).
"""

from fractions import Fraction
from typing import Any, cast

from riscv_tools.memory_map.core import Mismatch, platform_dict

PS_PER_S = 1_000_000_000_000
HZ_PER_MHZ = 1_000_000


def _mhz(platform: dict[str, Any], clock: str) -> Fraction | None:
    """Lê a frequência de um clock da seção `clocks`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    clock : str
        `core`, `fetch` ou `mem`.

    Returns
    -------
    Fraction or None
        A frequência em MHz, ou None quando o clock não é declarado ou
        não é um número.
    """
    entry = platform_dict(platform, "clocks").get(clock)
    if not isinstance(entry, dict) or "mhz" not in entry:
        return None
    fields = cast(dict[str, Any], entry)
    try:
        return Fraction(str(fields["mhz"]))
    except ValueError, ZeroDivisionError:
        return None


def _period_ps(hertz: Fraction) -> int | None:
    """Dá o período inteiro em ps de uma frequência inteira em hertz.

    Uma frequência como 133333333 Hz representa um período de 7500 ps. O
    período é aceito quando devolve a frequência com erro abaixo de
    1 Hz.

    Parameters
    ----------
    hertz : Fraction
        A frequência.

    Returns
    -------
    int or None
        O período, ou None quando a frequência não tem período inteiro.
    """
    if hertz.denominator != 1:
        return None
    period = round(PS_PER_S / hertz)
    if period < 1 or abs(Fraction(PS_PER_S, period) - hertz) >= 1:
        return None
    return period


def declared(platform: dict[str, Any]) -> bool:
    """Diz se a plataforma tem um clock `clocks.mem`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    bool
        True quando o clock do controlador existe.
    """
    return "mem" in platform_dict(platform, "clocks")


def core_hz(platform: dict[str, Any]) -> Fraction | None:
    """Dá a frequência do clock do core em hertz.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    Fraction or None
        `clocks.core.mhz` em Hz, ou None sem o clock.
    """
    mhz = _mhz(platform, "core")
    return None if mhz is None else mhz * HZ_PER_MHZ


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere a seção `clocks`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Os problemas; vazio quando a seção é coerente ou não existe.
    """
    found: list[Mismatch] = []
    for name in platform_dict(platform, "clocks"):
        mhz = _mhz(platform, name)
        if mhz is None or mhz <= 0:
            found.append(
                Mismatch(
                    "clocks", "", f"{name}.mhz is missing or not positive"
                )
            )
    if found or not declared(platform):
        return found
    clock = (_mhz(platform, "mem") or Fraction(1)) * HZ_PER_MHZ
    if _period_ps(clock) is None:
        found.append(
            Mismatch("clocks", "", f"mem {clock} Hz has no whole period in ps")
        )
    return found


def symbols(platform: dict[str, Any]) -> dict[str, int]:
    """Nomeia os valores da seção para as checagens.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: int}
        `CLOCKS.mem_mhz` e `CLOCKS.mem_tck_ps` (com `clocks.mem`),
        `CLOCKS.core_mhz` (arredondado) e `CLOCKS.core_phase_ps` (com
        `clocks.core`).
    """
    out: dict[str, int] = {}
    core = platform_dict(platform, "clocks").get("core")
    if isinstance(core, dict) and "phase_ps" in core:
        out["CLOCKS.core_phase_ps"] = int(
            cast(dict[str, Any], core)["phase_ps"]
        )
    core_rate = core_hz(platform)
    if core_rate is not None:
        out["CLOCKS.core_mhz"] = round(core_rate / HZ_PER_MHZ)
    if declared(platform):
        clock = int((_mhz(platform, "mem") or Fraction(0)) * HZ_PER_MHZ)
        out["CLOCKS.mem_mhz"] = clock // HZ_PER_MHZ
        out["CLOCKS.mem_tck_ps"] = round(PS_PER_S / clock)
    return out


def vhdl_lines(platform: dict[str, Any]) -> str:
    """Escreve as constantes VHDL do clock do controlador.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    str
        `SDRAM_CLOCK_HZ` e `SDRAM_TCK_PS`, cada uma precedida de um
        comentário; vazio sem `clocks.mem`.
    """
    if not declared(platform):
        return ""
    clock = int((_mhz(platform, "mem") or Fraction(0)) * HZ_PER_MHZ)
    return (
        "\n\t-- Frequência do clock do controlador da SDRAM, em Hz.\n"
        f"\tconstant SDRAM_CLOCK_HZ : positive := {clock};\n"
        "\t-- Período desse clock, em picossegundos: a base da conversão dos "
        "tempos do chip em ciclos.\n"
        f"\tconstant SDRAM_TCK_PS   : positive := {round(PS_PER_S / clock)};\n"
    )
