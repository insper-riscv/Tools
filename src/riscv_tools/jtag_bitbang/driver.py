"""Move os pinos do JTAG de um projeto simulado pelo `remote_bitbang`.

Um testbench `cocotb` chama `serve` com os sinais dos pinos, e o
OpenOCD (`riscv-tools debug --target remote-bitbang`) chega ao DTM do
projeto. O relógio do projeto corre à parte, então o hart continua
executando enquanto o OpenOCD decide.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from riscv_tools.jtag_bitbang.protocol import (
    BitbangServer,
    Command,
    Quit,
    Read,
    Reset,
    Write,
)


# Consultas vazias seguidas até o hospedeiro contar como ocioso.
_PATIENCE = 64


@dataclass(frozen=True)
class JtagPins:
    """Os sinais de JTAG de um projeto: cada um tem um `value`.

    Attributes
    ----------
    tck, tms, tdi : Any
        Entradas do projeto.
    tdo : Any
        Saída do projeto.
    trst_n : Any, optional
        Reset de teste, ativo em nível baixo; None num projeto sem ele.
    """

    tck: Any
    tms: Any
    tdi: Any
    tdo: Any
    trst_n: Any = None


def _level(pin: Any) -> int:
    """Lê o nível de uma saída do projeto.

    Parameters
    ----------
    pin : Any
        O sinal.

    Returns
    -------
    int
        0 ou 1; um nível indefinido ou flutuante, como antes do reset do
        TAP, é lido como 0.
    """
    try:
        return int(pin.value)
    except ValueError:
        return 0


def apply(pins: JtagPins, command: Command, replies: list[int]) -> bool:
    """Move os pinos conforme um comando.

    Parameters
    ----------
    pins : JtagPins
        Os sinais.
    command : Command
        O que o hospedeiro pediu. O reset de sistema (`srst`) não é um
        pino do TAP e é ignorado: quem reinicia o projeto é o Debug
        Module.
    replies : list of int
        Recebe o nível de `TDO` de um `Read`.

    Returns
    -------
    bool
        Verdadeiro quando o comando mudou uma entrada, e o
        tempo simulado tem de passar para o projeto vê-la.
    """
    if isinstance(command, Write):
        pins.tms.value = command.tms
        pins.tdi.value = command.tdi
        pins.tck.value = command.tck
        return True
    if isinstance(command, Read):
        replies.append(_level(pins.tdo))
        return False
    if isinstance(command, Reset) and pins.trst_n is not None:
        pins.trst_n.value = int(not command.trst)
        return True
    return False


async def _run_batch(
    server: BitbangServer,
    pins: JtagPins,
    commands: list[Command],
    wait: Callable[[], Awaitable[object]],
) -> None:
    """Aplica de uma vez o que chegou e responde às leituras.

    Parameters
    ----------
    server : BitbangServer
        O servidor.
    pins : JtagPins
        Os sinais do projeto.
    commands : list of Command
        Os comandos, em ordem.
    wait : Callable
        Dá o aguardável de meio período de `TCK`.
    """
    replies: list[int] = []
    for command in commands:
        if command == Quit():
            break
        if apply(pins, command, replies):
            await wait()
    server.reply(replies)
    if Quit() in commands:
        server.close()


async def serve(
    server: BitbangServer,
    pins: JtagPins,
    wait: Callable[[], Awaitable[object]],
    idle: Callable[[], Awaitable[object]] | None = None,
) -> None:
    """Atende um OpenOCD até ele encerrar.

    Parameters
    ----------
    server : BitbangServer
        O servidor que escuta.
    pins : JtagPins
        Os sinais do projeto.
    wait : Callable
        Dá o aguardável que deixa passar meio período de `TCK`, como
        `lambda: Timer(50, unit="ns")`. Também é aguardado enquanto não
        há o que fazer, para o projeto continuar rodando.
    idle : Callable, optional
        Aguardável mais longo, usado enquanto o hospedeiro está
        ocioso, para o simulador não acordar a cada meio período.
        Sem ele vale `wait`.
    """
    empty = 0
    while not server.closed:
        commands = server.poll()
        if commands:
            empty = 0
            await _run_batch(server, pins, commands, wait)
        else:
            empty += 1
            pause = idle if idle and empty > _PATIENCE else wait
            await pause()
