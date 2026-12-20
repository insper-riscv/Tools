"""Confere o que várias memórias de um lado precisam do mapa.

Os limites de cada segmento são do `riscv_tools.memory_map.segments`, que
os recusa na leitura. Estes são os que dependem da escolha de memória, que
o `--memory` pode mudar, e do que o decodificador de faixas do top e o SoC
em volta dele precisam.

O roteador do SoC cobre o conjunto inteiro, então o limite da janela de
uma memória não se aplica a elas (ver `memory.problems`).
"""

from typing import Any

from riscv_tools.memory_map import memory as memory_choice
from riscv_tools.memory_map.core import Mismatch, platform_dict
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.parts import data_parts, host_part, parts

# O decodificador conta a primeira base em KiB.
_KIB = 1024
# As palavras que o hospedeiro e o programa dividem, na última memória
# de dados, onde também fica a pilha.
_HOST_WORDS = ("tohost", "fromhost", "stdout")


def _decoder_details(
    choice: memory_choice.Memory, platform: dict[str, Any]
) -> list[str]:
    """Lista o que o decodificador de faixas precisa e falta."""
    rom = memory_choice.region_span(platform, "instr")
    wide = 1 << (memory_choice.MAX_WINDOW_BITS - 20)
    checks = (
        (
            platform.get("target") == "asic",
            "an ASIC platform has one instruction memory only",
        ),
        (
            rom is not None and rom[1] % _KIB != 0,
            "the first instruction memory starts on a 1 KiB bound",
        ),
        (
            not choice.instr_external,
            "several instruction memories need on_bus: true",
        ),
        (
            rom is not None and memory_choice.window_bits(rom, None) is None,
            "the instruction memories do not fit one aligned "
            f"{wide} MiB window",
        ),
    )
    return [detail for wrong, detail in checks if wrong]


def _host_words(platform: dict[str, Any]) -> list[str]:
    """Lista as palavras do hospedeiro fora da memória de dados mais alta."""
    top = host_part(platform)
    if top is None:
        return []
    reserved = platform_dict(platform, "reserved")
    return [
        f"reserved.{word} is not in the last data memory, the one of the "
        f"highest address, which starts at {top.base:#x} and holds the "
        "host words and the stack"
        for word in _HOST_WORDS
        if word in reserved
        and not top.base <= evaluate(reserved[word]["base"]) < top.end
    ]


def _data_details(
    choice: memory_choice.Memory, platform: dict[str, Any]
) -> list[str]:
    """Lista o que os decodificadores de dados precisam e falta."""
    ram = memory_choice.region_span(platform, "data")
    wide = 1 << (memory_choice.MAX_WINDOW_BITS - 20)
    checks = (
        (
            platform.get("target") == "asic",
            "an ASIC platform has one data memory only",
        ),
        (
            ram is not None and ram[1] % _KIB != 0,
            "the first data memory starts on a 1 KiB bound",
        ),
        (
            not choice.data_external,
            "several data memories need on_bus: true",
        ),
        (
            ram is not None and memory_choice.window_bits(None, ram) is None,
            f"the data memories do not fit one aligned {wide} MiB window",
        ),
    )
    return [d for wrong, d in checks if wrong] + _host_words(platform)


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere várias memórias de um lado contra a escolha de memória.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um `--memory` que tira do barramento um lado com várias
        memórias, um alvo ASIC, cujo top não tem decodificador, uma
        primeira base que não é múltiplo de 1 KiB, um envelope que não
        cabe numa janela alinhada e uma palavra do hospedeiro antes da
        última memória de dados. Vazio com uma memória por lado, ou
        quando a escolha falta ou é malformada, o que o `memory` relata.
    """
    if not (parts(platform) or data_parts(platform)):
        return []
    choice, found = memory_choice.read(platform)
    if choice is None or found:
        return []
    details = _decoder_details(choice, platform) if parts(platform) else []
    if data_parts(platform):
        details += _data_details(choice, platform)
    return [Mismatch("memory", "", detail) for detail in details]
