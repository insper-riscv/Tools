"""Envia uma imagem ao programa que a recebe, pela UART do JTAG."""

from collections.abc import Callable

from riscv_tools import uart_console
from riscv_tools.jtag import JtagLink

CHUNK = 16384
_SETTLE_SECONDS = 0.001

Reader = Callable[..., bytes]


def send_image(
    link: JtagLink,
    image: bytes,
    on_bytes: Callable[[bytes], None],
    reader: Reader = uart_console.read_console,
) -> int:
    """Entrega os bytes de uma imagem ao programa, em ordem.

    O programa lê o cabeçalho primeiro e depois tantos bytes de carga
    útil quanto o cabeçalho diz. Assim o fluxo é a própria imagem, sem
    enquadramento. O que o programa imprime enquanto isso vai para
    `on_bytes`.

    Parameters
    ----------
    link : JtagLink
        Qual cabo/chip JTAG usar no envio.
    image : bytes
        A imagem empacotada.
    on_bytes : callable
        Chamada com cada bloco que o programa imprime.
    reader : callable, optional
        A varredura da UART (`uart_console.read_console`), substituída
        nos testes.

    Returns
    -------
    int
        Quantos bytes foram enviados.
    """
    for start in range(0, len(image), CHUNK):
        reader(
            link,
            on_bytes,
            seconds=_SETTLE_SECONDS,
            send=image[start : start + CHUNK],
        )
    return len(image)
