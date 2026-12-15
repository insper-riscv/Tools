"""A primeira memória de instruções dentro do núcleo, com outras no bus.

O núcleo lê pela porta direta o que está abaixo do fim da BOOT_MEMORY do
`config_pkg`, que é uma potência de dois. Quando a primeira de várias
memórias de instrução é `onchip` e lida direto (`on_bus: false`), o
hardware recebe como BOOT_MEMORY a janela direta, de zero até a primeira
potência de dois que cobre a BOOT_MEMORY e essa memória, e como memória
de instruções o que está no barramento, a partir do fim da janela. O
mapa que o programa vê não muda: a BOOT_MEMORY continua do tamanho
escrito e a memória de instruções começa logo depois dela. Assim o
núcleo e o SoC não mudam, e o topo da placa junta o bloco do boot e o da
memória direta.

As memórias seguintes começam no fim da janela ou depois dele.
"""

from typing import Any

# O tipo de memória que o núcleo lê pela porta direta.
DIRECT_TYPE = "onchip"


def is_direct(seg: dict[str, Any]) -> bool:
    """Diz se um segmento é lido pela porta direta do núcleo.

    Parameters
    ----------
    seg : dict of {str: Any}
        O segmento.

    Returns
    -------
    bool
        Verdadeiro no `onchip` com `on_bus: false`.
    """
    return seg.get("type") == DIRECT_TYPE and seg.get("on_bus") is False


def window_end(end: int) -> int:
    """Dá o fim da janela direta que cobre até um endereço.

    Parameters
    ----------
    end : int
        O primeiro byte depois da primeira memória de instruções.

    Returns
    -------
    int
        A menor potência de dois maior ou igual a `end`.
    """
    return 1 << (end - 1).bit_length()
