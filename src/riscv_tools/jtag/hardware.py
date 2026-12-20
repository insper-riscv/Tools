"""Leitura ao vivo do `jtagconfig`: cada cabo e a cadeia atrás dele."""

import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from riscv_tools.process import (
    QUICK,
    ToolRefusedError,
    ToolTimeoutError,
    run_tool,
)

_CABLE_LINE = re.compile(r"^\s*\d+\)\s+(\S.*?)\s*$")
_DEVICE_LINE = re.compile(r"^\s+([0-9A-Fa-f]{8})\s+(\S.*?)\s*$")
_BUS_PORT = re.compile(r"\[(\d+-[\d.]+)\]\s*$")
_IDCODE = re.compile(r"0x([0-9A-Fa-f]{8})")
_VERSION_MASK = 0x0FFFFFFF


@dataclass(frozen=True)
class ChainDevice:
    """Um dispositivo de uma cadeia JTAG, como o `jtagconfig` imprime.

    Attributes
    ----------
    position : int
        Posição na cadeia, a partir de 1, o `@N` da identidade de
        dispositivo do Quartus.
    idcode : str
        O IDCODE em maiúsculas, com oito dígitos hex.
    name : str
        O padrão de nome que o `jtagconfig` imprime ao lado do IDCODE.
    """

    position: int
    idcode: str
    name: str

    @property
    def identity(self) -> str:
        """Devolve a identidade do dispositivo no formato do Quartus.

        Returns
        -------
        str
            A string `@N: name (0xIDCODE)` que o Quartus aceita como
            `-device_name`, no mesmo formato de `quartus.jtag_device`.
        """
        return f"@{self.position}: {self.name} (0x{self.idcode})"


@dataclass(frozen=True)
class Cable:
    """Um cabo listado pelo `jtagconfig` e a cadeia atrás dele.

    Attributes
    ----------
    name : str
        O nome do cabo, por exemplo `USB-Blaster [1-2]` ou
        `DE-SoC [USB-1]`; ele muda entre reinicializações, então serve
        só como argumento `-c` de uma sessão.
    devices : tuple of ChainDevice
        Os dispositivos da cadeia, em ordem; vazia quando a cadeia não
        pôde ser lida.
    error : str or None
        O texto que o `jtagconfig` imprimiu no lugar de uma cadeia (por
        exemplo `Unable to read device chain - JTAG chain broken`), ou
        None.
    """

    name: str
    devices: tuple[ChainDevice, ...]
    error: str | None = None

    @property
    def broken(self) -> bool:
        """Informa se a cadeia do cabo é dada como quebrada.

        Returns
        -------
        bool
            True quando o `jtagconfig` imprimiu um erro para este cabo.
        """
        return self.error is not None

    @property
    def bus_port(self) -> str | None:
        """Devolve o `<bus>-<port>` de um cabo `Name [bus-port]`.

        Returns
        -------
        str or None
            O `1-2` de `USB-Blaster [1-2]`, ou None para um nome sem
            isso (o USB-Blaster II imprime `DE-SoC [USB-1]`).
        """
        found = _BUS_PORT.search(self.name)
        return found.group(1) if found else None


def idcode_of(device_name: str | None) -> str | None:
    """Extrai o IDCODE JTAG de uma string de identidade de dispositivo.

    Parameters
    ----------
    device_name : str or None
        O `quartus.jtag_device` da configuração, por exemplo
        `@1: 5CE(BA4|FA4) (0x02B050DD)`.

    Returns
    -------
    str or None
        O IDCODE em maiúsculas (`02B050DD`), ou None quando a string não
        tem um.
    """
    found = _IDCODE.search(device_name or "")
    return found.group(1).upper() if found else None


def same_idcode(left: str, right: str) -> bool:
    """Compara dois IDCODEs sem os 4 bits de versão.

    Parameters
    ----------
    left, right : str
        IDCODEs de oito dígitos hex, em qualquer caixa.

    Returns
    -------
    bool
        True quando são iguais, ignorando o campo de versão que a IEEE
        1149.1 reserva nos 4 bits mais altos de todo IDCODE.
    """
    return (int(left, 16) & _VERSION_MASK) == (int(right, 16) & _VERSION_MASK)


def _cable(name: str, body: list[str]) -> Cable:
    """Monta um cabo pelo nome do cabeçalho e pelas linhas sob ele."""
    devices: list[ChainDevice] = []
    errors: list[str] = []
    for line in body:
        device = _DEVICE_LINE.match(line)
        if device:
            devices.append(
                ChainDevice(
                    len(devices) + 1,
                    device.group(1).upper(),
                    device.group(2),
                )
            )
        elif line.strip():
            errors.append(line.strip())
    return Cable(name, tuple(devices), " ".join(errors) or None)


def parse_jtagconfig(text: str) -> list[Cable]:
    """Interpreta a saída do `jtagconfig` em todos os cabos listados.

    Parameters
    ----------
    text : str
        A saída padrão do `jtagconfig`.

    Returns
    -------
    list of Cable
        Uma entrada por linha `N) <cable>`, na ordem impressa. Uma linha
        sob um cabo que não é um dispositivo (as mensagens "chain
        broken" e "unable to lock") vira o `error` do cabo.
    """
    blocks: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        header = _CABLE_LINE.match(line)
        if header:
            blocks.append((header.group(1), []))
        elif blocks:
            blocks[-1][1].append(line)
    return [_cable(name, body) for name, body in blocks]


def _run_jtagconfig(*, check: bool) -> subprocess.CompletedProcess[str]:
    """Executa o `jtagconfig` uma vez, capturando a saída como texto."""
    return run_tool(
        ["jtagconfig"],
        check=check,
        capture_output=True,
        text=True,
        timeout=QUICK,
    )


def read_cables() -> list[Cable]:
    """Executa o `jtagconfig` e lista cada cabo com sua cadeia.

    Esta é a única leitura do `jtagconfig` no projeto inteiro: a escolha
    do cabo, a identificação da placa e os diagnósticos passam todos por
    ela.

    Returns
    -------
    list of Cable
        Todos os cabos, possivelmente nenhum.

    Raises
    ------
    subprocess.CalledProcessError
        O `jtagconfig` rodou e falhou.
    """
    return parse_jtagconfig(_run_jtagconfig(check=True).stdout)


def _forced(cables: list[Cable], name: str, wanted: str | None) -> str:
    """Confere um cabo imposto pelo nome e o devolve."""
    found = next((c for c in cables if c.name == name), None)
    if found is None:
        listed = ", ".join(c.name for c in cables)
        raise RuntimeError(f"cable {name!r} not listed; cables: {listed}")
    if wanted and not any(
        same_idcode(d.idcode, wanted) for d in found.devices
    ):
        raise RuntimeError(f"cable {name!r} does not list the IDCODE {wanted}")
    return found.name


def _with_idcode(cables: Sequence[Cable], wanted: str | None) -> str | None:
    """Devolve o primeiro cabo cuja cadeia lista o IDCODE, se houver."""
    if not wanted:
        return None
    for listed in cables:
        if any(same_idcode(d.idcode, wanted) for d in listed.devices):
            return listed.name
    return None


def detect_jtag_hardware(
    device_name: str | None = None, cable: str | None = None
) -> str:
    """Detecta o nome atual do hardware JTAG para o -c do Quartus.

    O sufixo do nome reflete a topologia USB, não o cabo físico, e muda
    entre reinicializações, por isso é lido do `jtagconfig` e não da
    configuração. Numa máquina com vários cabos (a workstation tem
    quatro FPGAs), eles se distinguem pelo IDCODE do chip de cada cabo:
    com `device_name`, o devolvido é o cabo cuja cadeia lista esse
    IDCODE. A
    identificação de placa de `riscv_tools.board` se apoia em
    `read_cables` e acrescenta a porta USB a essa escolha.

    Parameters
    ----------
    device_name : str, optional
        A identidade do chip do projeto (`quartus.jtag_device`); o
        IDCODE dela escolhe o cabo. Sem ela, ou quando há um cabo só e
        ele não lista o IDCODE (cadeia quebrada, por exemplo), pega-se o
        primeiro cabo.

    cable : str, optional
        Um nome de cabo imposto por quem chama (`--cable`): ele tem de
        estar listado e, com `device_name`, sua cadeia tem de listar o
        IDCODE.

    Returns
    -------
    str
        O nome completo do cabo, por exemplo "USB-Blaster
        [<bus>-<port>]", como o `jtagconfig` informa no momento.

    Raises
    ------
    RuntimeError
        A saída do `jtagconfig` não tem linha de cabo (cabo
        desconectado, driver não carregado etc.), um cabo imposto não
        está listado ou não tem o IDCODE, ou há vários cabos e nenhum
        lista o IDCODE (o primeiro seria o de outra placa).
    """
    cables = read_cables()
    if not cables:
        raise RuntimeError("jtagconfig produced no cable line")
    wanted = idcode_of(device_name)
    if cable is not None:
        return _forced(cables, cable, wanted)
    found = _with_idcode(cables, wanted)
    if found is None and wanted and len(cables) > 1:
        listed = ", ".join(c.name for c in cables)
        raise RuntimeError(
            f"no cable lists the IDCODE {wanted}; cables: {listed}"
        )
    return found or cables[0].name


def jtag_chain_healthy() -> bool:
    """Confere se o `jtagconfig` informa uma cadeia funcionando.

    detect_jtag_hardware pode achar o cabo enquanto a cadeia sob ele
    está quebrada, porque "chain broken" é uma linha à parte na saída do
    `jtagconfig`. Serve para consultas repetidas depois de um
    desligamento e religamento físico.

    Returns
    -------
    bool
        False se o `jtagconfig` informa "chain broken" (sem distinguir
        maiúsculas) em qualquer ponto da saída, ou se o próprio
        `jtagconfig` nem consegue rodar (cabo desconectado, problema de
        driver etc., tratado como "ainda não está saudável" em vez de
        levantar exceção, já que a função é para ser chamada em laço).
        True caso contrário.
    """
    try:
        out = _run_jtagconfig(check=False)
    except OSError, ToolRefusedError, ToolTimeoutError:
        return False
    text = f"{out.stdout}\n{out.stderr}".lower()
    return "chain broken" not in text
