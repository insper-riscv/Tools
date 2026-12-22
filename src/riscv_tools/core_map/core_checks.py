"""Recusa os núcleos e memórias de boot que a toolchain não atende.

Cada regra é um problema da plataforma, achado antes de qualquer arquivo
ser gerado e pelo `check-memory-map`, com o que fazer na mensagem.

1. `V-B1`: o tamanho da BOOT_MEMORY não é uma potência de dois.
2. `V-B2`: `boot.wait_restart` não deixa espaço na BOOT_MEMORY para o
   laço de espera.
3. `V-I2`: a plataforma tem uma cache de instruções ou uma memória de
   instruções no barramento, e `core.extensions` não tem `Zifencei`. Sem
   `fence.i` o fetch mantém uma cópia velha do que o boot escreveu.

Uma plataforma sem nenhum dos dois não precisa de `Zifencei`, porque o
`fence.i` não tem efeito ali, então a extensão não é exigida. Só uma
cache de dados não conta, porque ela nunca guarda código que o fetch lê
(as instruções vêm de uma memória que o lado de dados não alcança), e o
`fence.i` então só descarrega dados.

A imagem tem as multilibs RV64 (`rv64i/lp64` e as outras), então um
núcleo de 64 bits não é recusado. A extensão `Q` é recusada quando o
bloco `core` é lido (veja `core_profile`), porque nenhum compilador da
imagem consegue gerá-la.
"""

from typing import Any, cast

from riscv_tools.core_map.march import extension_names, platform_core
from riscv_tools.mapping_access import subdict
from riscv_tools.memory_choice import memory as memory_choice
from riscv_tools.memory_map.core import Mismatch, platform_dict, platform_list
from riscv_tools.memory_map.expressions import evaluate

# Bytes que o laço de espera ocupa a partir de `wait_restart`: carregar
# o fim da memória de dados (lui e addi), ler o `fromhost`, desviar e
# saltar.
WAIT_LOOP_BYTES = 20


def _problem(detail: str) -> Mismatch:
    """Embrulha uma mensagem como um problema da plataforma.

    Parameters
    ----------
    detail : str
        O que está errado e o que fazer.

    Returns
    -------
    Mismatch
        O problema.
    """
    return Mismatch("platform", "", detail)


def boot_size_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere o tamanho da BOOT_MEMORY (V-B1, V-B2).

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada; a primeira região é a BOOT_MEMORY.

    Returns
    -------
    list of Mismatch
        V-B1 quando o tamanho não é uma potência de dois, e V-B2 quando
        `boot.wait_restart` está dentro da memória mas deixa menos que o
        laço de espera depois dele.
    """
    regions = platform_list(platform, "regions")
    if not regions:
        return []
    name = str(regions[0]["name"])
    size = evaluate(regions[0]["size"])
    end = evaluate(regions[0]["base"]) + size
    found: list[Mismatch] = []
    if size <= 0 or size & (size - 1):
        found.append(
            _problem(
                f"V-B1 {name} size {size} bytes is not a power of two; "
                "set memory.boot.size to 2K, 4K, 8K, ..."
            )
        )
    boot = platform_dict(platform, "boot")
    if "wait_restart" not in boot:
        return found
    wait = evaluate(boot["wait_restart"])
    if wait < end < wait + WAIT_LOOP_BYTES:
        found.append(
            _problem(
                f"V-B2 {name} ({size} bytes) ends {end - wait} bytes "
                f"after boot.wait_restart 0x{wait:X}, and the wait loop "
                f"needs {WAIT_LOOP_BYTES}; grow memory.boot.size or lower "
                "boot.wait_restart"
            )
        )
    return found


def fetch_sources(platform: dict[str, Any]) -> list[str]:
    """Nomeia o que afasta o fetch de instruções da memória.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of str
        A cache de instruções, a memória de instruções no barramento e a
        memória de dados que o fetch alcança, para os que a plataforma
        tem; vazio sem uma escolha em `memory` ou com uma inválida.
    """
    memory, invalid = memory_choice.read(platform)
    if memory is None or invalid:
        return []
    found: list[str] = []
    if memory.mem_l1i:
        found.append("an instruction cache")
    if memory.instr_external:
        found.append("the instruction memory on the bus")
    section = subdict(platform, "memory")
    ram = section.get("data")
    if isinstance(ram, dict) and cast(dict[str, Any], ram).get("fetch"):
        found.append("a data memory that the instruction fetch reaches")
    return found


def zifencei_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere que a plataforma tem o `Zifencei` de que precisa (V-I2).

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        V-I2 quando o fetch de instruções pode ver uma cópia do código
        (veja `fetch_sources`) e o núcleo não tem `Zifencei`; vazio
        quando a plataforma não tem nenhum dos dois, porque o `fence.i`
        então não tem efeito e a extensão não é exigida.
    """
    sources = fetch_sources(platform)
    if not sources:
        return []
    # Um nome de perfil inválido é problema de quem lê o perfil.
    try:
        isa_zifencei = "zifencei" in extension_names(platform_core(platform))
    except ValueError:
        return []
    if isa_zifencei:
        return []
    return [
        _problem(
            f"V-I2 the platform has {' and '.join(sources)}, so the "
            "instruction fetch can keep a copy of the code older than "
            "what the boot wrote, and only fence.i (the extension "
            "Zifencei) makes the fetch see it; add Zifencei to "
            "core.extensions, or remove the cache and the instruction "
            "memory on the bus"
        )
    ]


def core_problems(
    platform: dict[str, Any],
) -> list[Mismatch]:
    """Confere o núcleo contra o que a toolchain e as memórias exigem.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        V-I2 quando a plataforma precisa de `Zifencei` e o núcleo não
        tem.
    """
    return zifencei_problems(platform)


def problems(
    platform: dict[str, Any],
    xlen: int | None = None,
) -> list[Mismatch]:
    """Reúne os problemas da BOOT_MEMORY e do núcleo.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    xlen : int, optional
        Dado para uma variante do `config_pkg` (veja `config_pkg`), que
        uma prova formal pode fazer com 64 bits ou sem `Zifencei` de
        propósito; a regra do núcleo (V-I2) é então pulada, porque
        nenhum programa é construído para uma variante.

    Returns
    -------
    list of Mismatch
        Os problemas; vazio quando a plataforma é atendida.
    """
    found = boot_size_problems(platform)
    if xlen is None:
        found += core_problems(platform)
    return found
