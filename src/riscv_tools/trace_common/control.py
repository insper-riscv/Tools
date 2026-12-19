"""Configuração e coleta pela *Trace Control Interface* 1.0.

Os registradores são do codificador, do funil e do destino, comuns à
E-Trace e à N-Trace. O acesso passa por um `Bus`; o do OpenOCD usa o
servidor Tcl, que lê e escreve a memória pelo Debug Module. Só o
destino em RAM é lido pelo software: do `PIB` e do `ATB` quem recebe o
trace é uma sonda ou o barramento.
"""

import socket
import time
from collections.abc import Iterator, Mapping
from typing import NamedTuple, Protocol

from riscv_tools.trace_common.settings import TraceSettings

TE_CONTROL = 0x000
TE_FEATURES = 0x008
TE_DATA_CONTROL = 0x010
TS_CONTROL = 0x040
SINK_CONTROL = 0x000
SINK_START = 0x010
SINK_LIMIT = 0x018
SINK_WRITE = 0x020
SINK_READ = 0x028
SINK_DATA = 0x040

ACTIVE = 1 << 0
ENABLE = 1 << 1
TRACING = 1 << 2
EMPTY = 1 << 3
# Bit 3 de `trTeControl` e de `trRamControl`.
_STOP_ON_WRAP = 1 << 8
# `trPibMode`, bits 7:4: UART num pino, ou relógio e os pinos de dados.
_PIB_MODES = {0: 5, 1: 8, 2: 9, 4: 10, 8: 11, 16: 12}
_PIB_MODE_MASK = 0xF << 4
_SINKS = ("RAM", "PIB", "ATB")
_LAST_PORT = 65535
_POLLS = 100
_POLL_SECONDS = 0.01
_RETURN_MODES = {"NONE": 0, "COUNTER": 1, "PARTIAL": 2, "FULL": 3}
# Sincronização por pacotes, a cada 2^(4+4) deles.
_SYNC = (1 << 16) | (4 << 20)
# `trTeInstMode`: 3 básico (BTM) e 6 otimizado (HTM, E-Trace).
_BASELINE_MODE = 3
_OPTIMIZED_MODE = 6
# `trTeContext`.
_CONTEXT = 1 << 9
_DIFFERENTIAL = 2
# Otimizações que a plataforma não declara, por bit de
# `trTeInstFeatures`.
FEATURE_OPTIONS = {
    "sequential-jump": 1 << 2,
    "repeated-history": 1 << 8,
    "all-jumps": 1 << 9,
    "extend-address": 1 << 10,
}


def _optional_features(options: Mapping[str, str]) -> int:
    """Lê as opções de `configure` e dá os bits das otimizações."""
    bits = 0
    for key, value in options.items():
        if key == "mode" and value in ("btm", "htm"):
            continue
        if key not in FEATURE_OPTIONS or value not in ("true", "false"):
            raise ValueError(f"unknown trace option {key}={value}")
        bits |= FEATURE_OPTIONS[key] if value == "true" else 0
    return bits


def _mode(settings: TraceSettings, options: Mapping[str, str]) -> int:
    """Escolhe o `trTeInstMode`."""
    if settings.protocol != "NTRACE":
        return _OPTIMIZED_MODE
    default = "btm" if settings.ntrace_mode == "BTM" else "htm"
    wanted = options.get("mode", default)
    if settings.ntrace_mode not in ("BOTH", wanted.upper()):
        raise ValueError(f"the hardware has no {wanted} mode")
    return _BASELINE_MODE if wanted == "btm" else _OPTIMIZED_MODE


class Bus(Protocol):
    """Acesso de 32 bits ao espaço de endereços do alvo."""

    def read32(self, address: int) -> int:
        """Lê uma palavra.

        Parameters
        ----------
        address : int
            Endereço alinhado a 4.

        Returns
        -------
        int
            A palavra.
        """
        ...

    def write32(self, address: int, value: int) -> None:
        """Escreve uma palavra.

        Parameters
        ----------
        address : int
            Endereço alinhado a 4.
        value : int
            A palavra.
        """


class OpenOcdBus:
    """O alvo de um OpenOCD em execução, pelo servidor Tcl.

    Parameters
    ----------
    host : str, optional
        Onde o OpenOCD roda.
    port : int, optional
        Porta do servidor Tcl.

    Raises
    ------
    ValueError
        A porta está fora de 1 a 65535.
    """

    _END = b"\x1a"

    def __init__(self, host: str = "localhost", port: int = 6666) -> None:
        if not 1 <= port <= _LAST_PORT:
            raise ValueError(f"port {port} is out of 1 to {_LAST_PORT}")
        self._socket = socket.create_connection((host, port), timeout=30)

    def _command(self, command: str) -> str:
        """Roda um comando e devolve o resultado dele."""
        wrapped = f'format "%d %s" [catch {{{command}}} m] $m'
        self._socket.sendall(wrapped.encode("ascii") + self._END)
        reply = b""
        while not reply.endswith(self._END):
            part = self._socket.recv(4096)
            if not part:
                raise OSError("OpenOCD closed the connection")
            reply += part
        status, _, text = reply[:-1].decode("ascii").partition(" ")
        if status != "0":
            raise OSError(f"OpenOCD: {text}")
        return text

    def read32(self, address: int) -> int:
        """Lê uma palavra.

        Parameters
        ----------
        address : int
            Endereço alinhado a 4.

        Returns
        -------
        int
            A palavra.
        """
        return int(self._command(f"read_memory {address:#x} 32 1"), 0)

    def write32(self, address: int, value: int) -> None:
        """Escreve uma palavra.

        Parameters
        ----------
        address : int
            Endereço alinhado a 4.
        value : int
            A palavra.
        """
        self._command(f"write_memory {address:#x} 32 {value:#x}")

    def close(self) -> None:
        """Fecha a conexão."""
        self._socket.close()


class TraceControl(NamedTuple):
    """Os componentes de trace de um alvo.

    Parameters
    ----------
    bus : Bus
        Acesso ao alvo.
    encoder : int
        Endereço base do codificador.
    sink : int
        Endereço base do destino em RAM.
    funnel : int, optional
        Endereço base do funil entre os dois, ligado em `configure`;
        desligado ele descarta o fluxo. `None` sem funil.
    """

    bus: Bus
    encoder: int
    sink: int
    funnel: int | None = None

    def _wait(self, address: int, bit: int) -> None:
        """Espera um bit ficar em 1."""
        for _ in range(_POLLS):
            if self.bus.read32(address) & bit:
                return
            time.sleep(_POLL_SECONDS)
        raise OSError(f"timeout waiting on the register at {address:#x}")

    def _set(self, address: int, clear: int, set_bits: int) -> None:
        """Muda bits de um registrador."""
        value = self.bus.read32(address) & ~clear & 0xFFFFFFFF
        self.bus.write32(address, value | set_bits)

    def _wake(self, settings: TraceSettings) -> None:
        """Ativa os componentes e espera cada um."""
        for base in (self.encoder, self.sink, self.funnel):
            if base is None:
                continue
            if base == self.sink and settings.sink != "RAM":
                # Só `active` num `PIB` ativo zeraria o divisor.
                self._set(base, ENABLE, ACTIVE)
            else:
                self.bus.write32(base, ACTIVE)
            self._wait(base, ACTIVE)

    def configure(
        self,
        settings: TraceSettings,
        options: Mapping[str, str] | None = None,
    ) -> None:
        """Acorda os componentes e escreve os modos da plataforma.

        Parameters
        ----------
        settings : TraceSettings
            O trace da plataforma.
        options : mapping of str to str, optional
            `mode` (`btm` ou `htm`, na N-Trace) e as chaves de
            `FEATURE_OPTIONS`, com `true` ou `false`.

        Raises
        ------
        ValueError
            Uma opção desconhecida, um modo que o hardware não tem ou um
            destino em memória do sistema.
        """
        if settings.sink not in _SINKS:
            raise ValueError(f"trace configure has no {settings.sink} sink")
        options = options or {}
        optional = _optional_features(options)
        mode = _mode(settings, options)
        self._wake(settings)
        if self.funnel is not None:
            self.bus.write32(self.funnel, ACTIVE | ENABLE)
        self._configure_sink(settings)
        ntrace = settings.protocol == "NTRACE"
        control = ACTIVE | (mode << 4) | _SYNC | (int(ntrace) << 24)
        if settings.context_bits:
            control |= _CONTEXT
        self.bus.write32(self.encoder + TE_CONTROL, control)
        features = (
            optional
            | (int(settings.return_mode != "NONE") << 3)
            | (int(settings.bpred_bits > 0) << 4)
            | (int(settings.jtc_bits > 0) << 5)
            | (_RETURN_MODES[settings.return_mode] << 6)
        )
        self.bus.write32(self.encoder + TE_FEATURES, features)
        if settings.data:
            data = ENABLE | (_DIFFERENTIAL << 18)
            self.bus.write32(self.encoder + TE_DATA_CONTROL, data)
        if settings.time_bits:
            stamps = ACTIVE | ENABLE | (2 << 4) | (1 << 15)
            self.bus.write32(self.encoder + TS_CONTROL, stamps)

    def _configure_sink(self, settings: TraceSettings) -> None:
        """Prepara o destino, desligado, para o `start`."""
        control = self.sink + SINK_CONTROL
        if settings.sink == "RAM":
            self.bus.write32(control, ACTIVE)
            start = self.bus.read32(self.sink + SINK_START)
            self.bus.write32(self.sink + SINK_WRITE, start)
        elif settings.sink == "PIB":
            # O divisor fica como está: é o valor seguro da placa.
            mode = _PIB_MODES[settings.pib_width]
            self._set(control, ENABLE | _PIB_MODE_MASK, mode << 4)
        else:
            self._set(control, ENABLE, ACTIVE)

    def start(self, stop_on_wrap: bool = False) -> None:
        """Liga o destino, o codificador e o trace de instruções.

        Parameters
        ----------
        stop_on_wrap : bool, optional
            Para na RAM cheia em vez de sobrescrever o começo.
        """
        wrap = _STOP_ON_WRAP if stop_on_wrap else 0
        self._set(self.sink + SINK_CONTROL, _STOP_ON_WRAP, ENABLE | wrap)
        self._set(self.encoder + TE_CONTROL, 0, ENABLE)
        self._set(self.encoder + TE_CONTROL, 0, TRACING)

    def stop(self) -> None:
        """Desliga o trace e espera o que está em trânsito.

        O funil esvazia antes de o destino desligar e volta a ficar
        ligado, como `configure` o deixa, para um novo `start`.
        """
        control = self.encoder + TE_CONTROL
        self._set(control, TRACING, 0)
        self._set(control, ENABLE, 0)
        self._wait(control, EMPTY)
        if self.funnel is not None:
            self._set(self.funnel, ENABLE, 0)
            self._wait(self.funnel, EMPTY)
        self._set(self.sink + SINK_CONTROL, ENABLE, 0)
        self._wait(self.sink + SINK_CONTROL, EMPTY)
        if self.funnel is not None:
            self._set(self.funnel, 0, ENABLE)

    def _words(self, first: int, end: int) -> Iterator[int]:
        """Lê as palavras de um trecho da RAM."""
        if first >= end:
            return
        self.bus.write32(self.sink + SINK_READ, first)
        for _ in range(first, end, 4):
            yield self.bus.read32(self.sink + SINK_DATA)

    def collect(self) -> tuple[bytes, bool]:
        """Lê o trace gravado, do byte mais antigo ao mais novo.

        Returns
        -------
        tuple of (bytes, bool)
            O conteúdo e se a RAM deu a volta, caso em que o começo do
            trace se perdeu.
        """
        start = self.bus.read32(self.sink + SINK_START)
        # O limite é o endereço da última palavra.
        end = self.bus.read32(self.sink + SINK_LIMIT) + 4
        pointer = self.bus.read32(self.sink + SINK_WRITE)
        wrapped = bool(pointer & 1)
        write = pointer & ~3
        words = list(self._words(write, end)) if wrapped else []
        words += self._words(start, write)
        data = b"".join(word.to_bytes(4, "little") for word in words)
        return data, wrapped
