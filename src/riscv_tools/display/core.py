"""O lado do hospedeiro do registrador de sete segmentos da plataforma.

Os dígitos do display são um registrador de quatro bits por dígito
(`quartus.display_digits`, 6 por padrão, ou seja, 24 bits) que o
programa ou o hospedeiro escreve (ver seg_display em Memory). Este
módulo o lê e o escreve pela instância Virtual JTAG do registrador. Só
mecanismo, sem política.
"""

from riscv_tools.jtag import JtagLink
from riscv_tools.jtag.link import TCL_DIR
from riscv_tools.process import (
    NO_LIMIT,
    allow_only,
    clean_environment,
    run_tool,
)

VALUE_PREFIX = "VALUE="
FLAG_PREFIX = "FLAG="
CHECK_PREFIX = "CHECKED="
MAX_VALUE = 0xFFFFFF
DEFAULT_DIGITS = 6
# HEX5 e HEX4 mostram "AC" enquanto os ELFs do ACT4 rodam
ACT_PREFIX = 0xAC0000
MAX_ACT_NUMBER = 9999
MAX_TEST_NUMBER = 999999


def _decimal_digits(number: int) -> int:
    """Escreve os dígitos decimais do número como hex: 59 vira 0x59."""
    return int(str(number), 16)


def encode_act(number: int) -> int:
    """Valor do registrador enquanto roda o ELF number do ACT4.

    HEX5 e HEX4 mostram ``A`` e ``C``; de HEX3 a HEX0 aparece o número
    em decimal, então o primeiro ELF mostra ``AC0001`` e o 59º
    ``AC0059``.

    Parameters
    ----------
    number : int
        Posição do ELF na sessão, contada a partir de 1.

    Returns
    -------
    int
        O valor do registrador.

    Raises
    ------
    ValueError
        O número não está entre 1 e 9999.
    """
    if not 1 <= number <= MAX_ACT_NUMBER:
        raise ValueError(
            f"the ELF number {number} is not between 1 and {MAX_ACT_NUMBER}"
        )
    return ACT_PREFIX | _decimal_digits(number)


def encode_test(number: int) -> int:
    """Valor do registrador enquanto roda o programa próprio number.

    O número aparece em decimal, com seis dígitos, de ``000001`` a
    ``999999``.

    Parameters
    ----------
    number : int
        Posição do programa na sessão, contada a partir de 1.

    Returns
    -------
    int
        O valor do registrador.

    Raises
    ------
    ValueError
        O número não está entre 1 e 999999.
    """
    if not 1 <= number <= MAX_TEST_NUMBER:
        raise ValueError(
            f"the test number {number} is not between 1 and {MAX_TEST_NUMBER}"
        )
    return _decimal_digits(number)


def decode_value(output: str) -> int:
    """Acha o valor do registrador na saída do script.

    Parameters
    ----------
    output : str
        Tudo o que o script imprimiu.

    Returns
    -------
    int
        O valor da última linha ``VALUE=<dígitos hex>``.

    Raises
    ------
    RuntimeError
        A saída não tem essa linha.
    """
    for raw in reversed(output.splitlines()):
        line = raw.strip()
        if line.startswith(VALUE_PREFIX):
            return int(line[len(VALUE_PREFIX) :], 16)
    raise RuntimeError(f"the display script printed no value: {output!r}")


def _digits(link: JtagLink | None) -> int:
    """Dígitos do registrador de display da placa da ligação."""
    return getattr(link, "display_digits", DEFAULT_DIGITS)


def _env(link: JtagLink) -> dict[str, str]:
    """Ambiente do display.tcl: os dígitos do registrador."""
    return {
        **clean_environment(),
        "RV32_DISPLAY_DIGITS": str(_digits(link)),
    }


def _run(link: JtagLink, *args: str) -> int:
    """Executa o display.tcl com args e devolve o valor informado."""
    cmd = [
        "quartus_stp",
        "-t",
        str(TCL_DIR / "display.tcl"),
        link.hardware_name,
        link.device_name,
        *args,
    ]
    done = run_tool(
        cmd,
        capture_output=True,
        text=True,
        check=False,
        env=_env(link),
        allowed=allow_only(cmd[0]),
        timeout=NO_LIMIT,
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"display.tcl failed ({done.returncode}): {done.stderr}"
        )
    return decode_value(done.stdout)


def check_display(link: JtagLink, count: int) -> int:
    """Escreve count valores pseudoaleatórios e relê cada um.

    Parameters
    ----------
    link : JtagLink
        Qual cabo e chip JTAG usar.
    count : int
        Quantos valores escrever.

    Returns
    -------
    int
        Quantas leituras diferiram do que foi escrito.

    Raises
    ------
    RuntimeError
        O script falhou ou não imprimiu resultado.
    """
    cmd = [
        "quartus_stp",
        "-t",
        str(TCL_DIR / "display.tcl"),
        link.hardware_name,
        link.device_name,
        "check",
        str(count),
    ]
    done = run_tool(
        cmd,
        capture_output=True,
        text=True,
        check=False,
        env=_env(link),
        allowed=allow_only(cmd[0]),
        timeout=NO_LIMIT,
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"display.tcl failed ({done.returncode}): {done.stderr}"
        )
    for line in done.stdout.splitlines():
        if line.startswith(CHECK_PREFIX):
            return int(line.rsplit("=", 1)[1])
    raise RuntimeError(
        f"the display script printed no result: {done.stdout!r}"
    )


def read_display(link: JtagLink) -> int:
    """Lê o registrador.

    Parameters
    ----------
    link : JtagLink
        Qual cabo e chip JTAG usar.

    Returns
    -------
    int
        O valor, com quatro bits por dígito do display.
    """
    return _run(link, "read")


def write_display(link: JtagLink, value: int) -> int:
    """Escreve o registrador e o relê.

    Parameters
    ----------
    link : JtagLink
        Qual cabo e chip JTAG usar.
    value : int
        O valor a mostrar, com quatro bits por dígito do display.

    Returns
    -------
    int
        O que o registrador contém depois da escrita.

    Raises
    ------
    ValueError
        O valor não cabe nos bits do registrador (quatro por dígito).
    """
    digits = _digits(link)
    if not 0 <= value < 1 << (4 * digits):
        raise ValueError(
            f"the value {value} does not fit in {4 * digits} bits"
        )
    return _run(link, "write", f"{value:0{digits}x}")


def _run_fail(link: JtagLink, action: str) -> bool:
    """Roda o modo fail (read, set, clear) e devolve a flag."""
    cmd = [
        "quartus_stp",
        "-t",
        str(TCL_DIR / "display.tcl"),
        link.hardware_name,
        link.device_name,
        "fail",
        action,
    ]
    done = run_tool(
        cmd,
        capture_output=True,
        text=True,
        check=False,
        env=_env(link),
        allowed=allow_only(cmd[0]),
        timeout=NO_LIMIT,
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"display.tcl failed ({done.returncode}): {done.stderr}"
        )
    for raw in reversed(done.stdout.splitlines()):
        line = raw.strip()
        if line.startswith(FLAG_PREFIX):
            return line[len(FLAG_PREFIX) :] == "1"
    raise RuntimeError(f"the display script printed no flag: {done.stdout!r}")


def write_fail(link: JtagLink, failed: bool) -> bool:
    """Liga ou desliga a flag de falha e a relê.

    Parameters
    ----------
    link : JtagLink
        Qual cabo e chip JTAG usar.
    failed : bool
        True para ligar a flag (o LED acende), False para desligá-la.

    Returns
    -------
    bool
        O que a flag contém depois da escrita.
    """
    return _run_fail(link, "set" if failed else "clear")
