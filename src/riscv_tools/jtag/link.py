"""Identifica uma conexão JTAG e roda os scripts .tcl embutidos."""

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from riscv_tools.proc import run_streaming
from riscv_tools.process import clean_environment

TCL_DIR = Path(__file__).resolve().parent / "tcl"


@dataclass(frozen=True)
class JtagLink:
    """Identifica uma conexão JTAG: qual cabo e qual chip nele.

    Attributes
    ----------
    hardware_name : str
        O nome do cabo "USB-Blaster [<bus>-<port>]", detectado ao vivo
        (ver hardware.detect_jtag_hardware) em vez de lido da
        configuração; ele muda entre reinicializações e renumerações do
        hub.
    device_name : str
        A string de identidade JTAG do chip alvo, vinda da configuração
        de um projeto (`quartus.jtag_device`), estável entre
        reinicializações, ao contrário de hardware_name.
    sdram_instance : int
        Índice da instância Virtual JTAG da porta de depuração da SDRAM,
        vindo da configuração de um projeto
        (`quartus.sdram_debug_instance`).
    display_digits : int
        Dígitos do registrador do display de sete segmentos da placa,
        vindo da configuração de um projeto (`quartus.display_digits`);
        o registrador tem quatro bits por dígito.
    sdram_protocol : str
        Como controlar a porta de depuração da SDRAM. "capabilities" lê
        a palavra de capacidades do bitstream; "memory-v0.6" é o
        protocolo legado, anterior a essa palavra.
    """

    hardware_name: str
    device_name: str
    sdram_instance: int = 0
    display_digits: int = 6
    # O protocolo legado explícito verifica hold e CRC no hardware.
    sdram_protocol: str = "capabilities"


def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[Any]:
    """Executa um subprocesso, ecoando antes a linha de comando.

    Um invólucro fino de riscv_tools.proc.run_streaming; veja lá o
    motivo do streaming e da classificação. Fica como função própria (em
    vez de cada chamador importar run_streaming direto) para que os
    chamadores e a documentação deste módulo continuem a se referir a
    "jtag.link.run".

    Parameters
    ----------
    cmd : list of str
        Lista de argumentos a executar (mesmo formato do primeiro
        argumento de subprocess.run).
    **kw : Any
        Argumentos nomeados extras repassados a subprocess.Popen (por
        exemplo cwd).

    Returns
    -------
    subprocess.CompletedProcess
        O subprocesso concluído: .stdout/.stderr são sempre texto (nunca
        None), mesmo para um chamador que historicamente pedia
        capture=False.

    Raises
    ------
    subprocess.CalledProcessError
        cmd saiu com código diferente de zero; .stdout/.stderr são
        preenchidos como acima.
    """
    return cast("subprocess.CompletedProcess[Any]", run_streaming(cmd, **kw))


def run_tcl(
    link: JtagLink, script_name: str, *args: Any
) -> subprocess.CompletedProcess[Any]:
    """Executa pelo quartus_stp um dos scripts de tcl/ deste pacote.

    Sempre passa (hardware_name, device_name) primeiro, depois *args. O
    índice da instância de depuração da SDRAM vai na variável de
    ambiente RV32_SDRAM_DEBUG_INSTANCE, que os scripts sdram_*.tcl
    leem, e os dígitos do display na RV32_DISPLAY_DIGITS, que o
    display.tcl lê.

    Parameters
    ----------
    link : JtagLink
        Contra qual cabo e chip JTAG rodar o script.
    script_name : str
        Nome do arquivo .tcl sob o diretório jtag/tcl/ deste pacote (por
        exemplo "write_full.tcl").
    *args : Any
        Argumentos posicionais extras acrescentados depois de
        (hardware_name, device_name) na linha de comando, cada um
        convertido em str.

    Returns
    -------
    subprocess.CompletedProcess
        O subprocesso concluído (ver run): .stdout/.stderr são sempre
        texto, precise o chamador interpretá-los ou não (por exemplo
        mem_edit.read_words precisa; a maioria dos chamadores só deixa o
        run() imprimi-los).
    """
    script = TCL_DIR / script_name
    cmd = [
        "quartus_stp",
        "-t",
        str(script),
        link.hardware_name,
        link.device_name,
        *[str(a) for a in args],
    ]
    env = {
        **clean_environment(),
        "RV32_SDRAM_DEBUG_INSTANCE": str(link.sdram_instance),
        "RV32_DISPLAY_DIGITS": str(link.display_digits),
    }
    return run(cmd, env=env)
