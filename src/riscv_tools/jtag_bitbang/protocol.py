"""O protocolo `remote_bitbang` do OpenOCD, do lado do servidor.

O OpenOCD move os pinos do JTAG um caractere por vez, por TCP. Este
módulo decodifica os caracteres e cuida do socket; quem move os pinos
(um testbench `cocotb`, um modelo em Python) é o chamador.
"""

import socket
from dataclasses import dataclass
from typing import Self

_CHUNK = 4096
# Segundos para o OpenOCD receber as respostas.
_SEND_TIMEOUT = 10.0


@dataclass(frozen=True)
class Write:
    """Define os três pinos que o hospedeiro comanda.

    Attributes
    ----------
    tck, tms, tdi : int
        Os níveis, 0 ou 1.
    """

    tck: int
    tms: int
    tdi: int


@dataclass(frozen=True)
class Read:
    """Pede o nível de `TDO`."""


@dataclass(frozen=True)
class Reset:
    """Define as linhas de reset.

    Attributes
    ----------
    trst, srst : bool
        Verdadeiro enquanto a linha está ativa.
    """

    trst: bool
    srst: bool


@dataclass(frozen=True)
class Quit:
    """O hospedeiro fecha a conexão."""


Command = Write | Read | Reset | Quit

_COMMANDS: dict[str, Command] = {
    **{str(n): Write(n >> 2 & 1, n >> 1 & 1, n & 1) for n in range(8)},
    "R": Read(),
    "r": Reset(trst=False, srst=False),
    "s": Reset(trst=False, srst=True),
    "t": Reset(trst=True, srst=False),
    "u": Reset(trst=True, srst=True),
    "Q": Quit(),
}


def decode(data: bytes) -> list[Command]:
    """Transforma o que o hospedeiro enviou em comandos.

    Parameters
    ----------
    data : bytes
        Os caracteres. Os que não movem um pino do JTAG, como o LED
        (`B`, `b`), as pausas (`Z`, `z`) e os do SWD, são descartados.

    Returns
    -------
    list of Command
        Os comandos, em ordem.
    """
    found = (_COMMANDS.get(chr(byte)) for byte in data)
    return [command for command in found if command is not None]


class BitbangServer:
    """Um servidor `remote_bitbang` no loopback, para um OpenOCD.

    Parameters
    ----------
    port : int
        A porta TCP; 0 toma uma livre (ver `port`).

    Attributes
    ----------
    port : int
        A porta em uso.
    closed : bool
        Verdadeiro depois que o hospedeiro desconectou.
    """

    def __init__(self, port: int) -> None:
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Só o OpenOCD da mesma máquina move os pinos.
        try:
            self._listener.bind(("127.0.0.1", port))
            self._listener.listen(1)
        except OSError, OverflowError:
            self._listener.close()
            raise
        self._listener.setblocking(False)
        self._client: socket.socket | None = None
        self.port = int(self._listener.getsockname()[1])
        self.closed = False

    def __enter__(self) -> Self:
        """Devolve o servidor.

        Returns
        -------
        BitbangServer
            Ele mesmo.
        """
        return self

    def __exit__(self, *_: object) -> None:
        """Fecha os dois sockets."""
        self.close()

    def close(self) -> None:
        """Fecha a conexão e para de escutar."""
        if self._client is not None:
            self._client.close()
        self._listener.close()
        self.closed = True

    def poll(self) -> list[Command]:
        """Pega o que chegou, sem esperar.

        Returns
        -------
        list of Command
            Os comandos; vazio enquanto não há o que fazer.
        """
        if self.closed:
            return []
        try:
            if self._client is None:
                self._client, _ = self._listener.accept()
                self._client.setblocking(False)
            data = self._client.recv(_CHUNK)
        except BlockingIOError:
            return []
        except ConnectionError:
            data = b""
        if not data:
            self.close()
            return [Quit()]
        return decode(data)

    def reply(self, bits: list[int]) -> None:
        """Envia os níveis de `TDO` pedidos.

        Parameters
        ----------
        bits : list of int
            Um 0 ou 1 para cada `Read`, em ordem.
        """
        if bits and self._client is not None and not self.closed:
            answer = "".join("1" if bit else "0" for bit in bits)
            # A leitura não bloqueia; o envio espera o outro lado.
            self._client.settimeout(_SEND_TIMEOUT)
            try:
                self._client.sendall(answer.encode("ascii"))
                self._client.setblocking(False)
            except ConnectionError, TimeoutError:
                self.close()
