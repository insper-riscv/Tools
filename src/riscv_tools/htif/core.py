"""Lê a palavra tohost do HTIF e escreve fromhost pelo JTAG."""

from typing import Any

from riscv_tools import ram_target
from riscv_tools.config_schema import view
from riscv_tools.config_views import HostMemory
from riscv_tools.htif.header import FROMHOST_OFFSET
from riscv_tools.jtag import JtagLink

#: Palavra baixa de tohost de um teste que passou. Uma falha é
#: (code << 1) | 1, com code != 0.
PASS = 1


def is_done(tohost: int) -> bool:
    """Diz se uma palavra baixa de tohost indica o fim do teste.

    Parameters
    ----------
    tohost : int
        A palavra baixa de tohost.

    Returns
    -------
    bool
        True quando o bit 0 está ligado (sucesso ou falha).
    """
    return bool(tohost & 1)


def fail_code(tohost: int) -> int:
    """Devolve o código de falha que a palavra baixa de tohost traz.

    Parameters
    ----------
    tohost : int
        A palavra baixa de um teste terminado (bit 0 ligado).

    Returns
    -------
    int
        0 para sucesso, senão o código passado a RV32_FAIL().
    """
    return 0 if tohost == PASS else tohost >> 1


def word_offset(data_base: int, addr: int, *, relative: bool = True) -> int:
    """Calcula o deslocamento em palavras de um endereço de byte.

    - relative=True (padrão): deslocamento a partir da base da memória
      de dados, (addr - data_base) // 4, que é o que o In-System Memory
      Content Editor espera.
    - relative=False: deslocamento absoluto em palavras, addr // 4, para
      código que lê o barramento de endereços da CPU diretamente (por
      exemplo um testbench cocotb), que sempre traz endereços absolutos.

    Os dois diferem sempre que data_base != 0, e escolher o errado faz
    todo acesso a tohost e fromhost errar sem aviso.

    Parameters
    ----------
    data_base : int
        Endereço de byte da base da RAM (memory.data_base). Ignorado
        quando relative=False.
    addr : int
        O endereço de byte a converter (por exemplo memory.tohost_addr),
        sempre absoluto nos dois casos.
    relative : bool
        Qual convenção usar. O padrão é True, a convenção do JTAG.

    Returns
    -------
    int
        O deslocamento em palavras, na convenção de `relative`.
    """
    if relative:
        return (addr - data_base) // 4
    return addr // 4


def read_tohost(
    link: JtagLink,
    data_mem_instance: ram_target.RamTarget,
    data_base: int,
    tohost_addr: int,
) -> int:
    """Lê a palavra baixa de tohost.

    Vale 0 enquanto o teste roda, 1 para sucesso e (code << 1) | 1 para
    falha. O teste a escreve com RV32_PASS() e RV32_FAIL().

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    data_mem_instance : int or SdramDebugRam
        Como se chega à memória de dados (ver ram_target).
    data_base : int
        Endereço de byte da base da RAM (memory.data_base).
    tohost_addr : int
        Endereço de byte de tohost (memory.tohost_addr).

    Returns
    -------
    int
        A palavra baixa de tohost.
    """
    words = ram_target.read_words(
        link, data_mem_instance, word_offset(data_base, tohost_addr), 1
    )
    return words[0]


def pulse_fromhost(
    link: JtagLink,
    data_mem_instance: ram_target.RamTarget,
    data_base: int,
    fromhost_addr: int,
) -> None:
    """Escreve em fromhost uma palavra não nula, o pedido de reinício.

    Um core que espera em rv32_wait_restart (crt0.S) então volta para
    _start e roda o que estiver carregado na memória de instruções.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    data_mem_instance : int or SdramDebugRam
        Como se chega à memória de dados (ver ram_target).
    data_base : int
        Endereço de byte da base da RAM (memory.data_base).
    fromhost_addr : int
        Endereço de byte de fromhost (memory.fromhost_addr).
    """
    ram_target.write_word(
        link, data_mem_instance, word_offset(data_base, fromhost_addr), 1
    )


def clear_tohost(
    link: JtagLink,
    data_mem_instance: ram_target.RamTarget,
    data_base: int,
    tohost_addr: int,
) -> None:
    """Volta as duas palavras de tohost a 0 antes de um teste começar.

    Sem isso, o teste seria julgado pelo que o anterior deixou em
    tohost. Um código de boot que não a zera faz o host ler o resultado
    velho de imediato e relatar um teste que nunca rodou.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    data_mem_instance : int or SdramDebugRam
        Como se chega à memória de dados (ver ram_target).
    data_base : int
        Endereço de byte da base da RAM (memory.data_base).
    tohost_addr : int
        Endereço de byte de tohost (memory.tohost_addr).
    """
    offset = word_offset(data_base, tohost_addr)
    ram_target.write_word(link, data_mem_instance, offset, 0)
    ram_target.write_word(link, data_mem_instance, offset + 1, 0)


def read_tohost_configured(link: JtagLink, cfg: dict[str, Any]) -> int:
    """Lê o tohost da memória de dados do projeto.

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    cfg : dict of {str: Any}
        O config.yaml carregado, com `memory` e o backend da memória de
        dados.

    Returns
    -------
    int
        A palavra baixa de tohost (ver read_tohost).
    """
    memory = view(cfg, "memory", HostMemory)
    return read_tohost(
        link,
        ram_target.target_from_config(cfg, link),
        memory.data_base,
        memory.tohost_addr,
    )


def clear_tohost_configured(link: JtagLink, cfg: dict[str, Any]) -> None:
    """Zera o tohost da memória de dados do projeto.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    cfg : dict of {str: Any}
        O config.yaml carregado, com `memory` e o backend da memória de
        dados.
    """
    memory = view(cfg, "memory", HostMemory)
    clear_tohost(
        link,
        ram_target.target_from_config(cfg, link),
        memory.data_base,
        memory.tohost_addr,
    )


def pulse_fromhost_configured(link: JtagLink, cfg: dict[str, Any]) -> None:
    """Escreve o fromhost da memória de dados do projeto.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    cfg : dict of {str: Any}
        O config.yaml carregado, com `memory` e o backend da memória de
        dados. Sem `memory.fromhost_addr`, o `fromhost` fica
        `FROMHOST_OFFSET` bytes acima do `tohost`, como no
        `rv32_test.h`.
    """
    memory = view(cfg, "memory", HostMemory)
    fromhost_addr = memory.fromhost_addr
    if fromhost_addr is None:
        fromhost_addr = memory.tohost_addr + FROMHOST_OFFSET
    pulse_fromhost(
        link,
        ram_target.target_from_config(cfg, link),
        memory.data_base,
        fromhost_addr,
    )
