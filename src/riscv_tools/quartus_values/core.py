"""Confere o que vai para um arquivo ou comando do Quartus.

O `.qsf` e o `.qpf` são Tcl, e o `-o` do `quartus_pgm` tem sintaxe
própria. Os valores vêm de manifestos YAML e do catálogo de placas, e
um `[`, um `$` ou um `;` neles executaria um comando em vez de
atribuir um texto. Este módulo recusa o valor em vez de escapá-lo,
porque nenhum nome, pino ou caminho legítimo usa esses caracteres.
"""

import re

# Caracteres que o Tcl interpreta, entre aspas ou fora delas.
_TCL = re.compile(r'[\x00-\x1f\x7f\[\]$\\{}";]')
_SPACE = re.compile(r"\s")
# O padrão do nó de relógio do PLL: o nome hierárquico que o Quartus
# mostra (`<instance>|altpll_component|auto_generated|pll1|clk[N]`).
# Só letras, dígitos e os separadores desse nome; nenhum espaço, aspas,
# chave, barra invertida, `$` nem `;`.
_NODE_PATTERN = re.compile(r"[A-Za-z0-9_.|~:<>\[\]*-]+")
_TARGET = r"[A-Za-z_][A-Za-z0-9_]*(?:\[(?:\d+|\*)\])?"
_TARGET_ONLY = re.compile(_TARGET)
# Atribuições que o arquivo de família pode escrever: só configuração do
# dispositivo e dos pinos. Nenhuma delas nomeia um arquivo ou comando,
# que o Quartus leria como Tcl (`*_FILE`, `*_SCRIPT`, `*_COMMAND`). A
# força de corrente e o registro rápido saem do catálogo da placa, pelo
# `pin_assignments`, e não entram aqui.
_FAMILY_NAMES = frozenset(
    {
        "ACTIVE_SERIAL_CLOCK",
        "CRC_ERROR_OPEN_DRAIN",
        "CYCLONEII_RESERVE_NCEO_AFTER_CONFIGURATION",
        "ENABLE_BOOT_SEL_PIN",
        "ENABLE_CONFIGURATION_PINS",
        "ENABLE_INIT_DONE_OUTPUT",
        "ERROR_CHECK_FREQUENCY_DIVISOR",
        "FITTER_EFFORT",
        "INTERNAL_FLASH_UPDATE_MODE",
        "IO_STANDARD",
        "MAX_CORE_JUNCTION_TEMP",
        "MIN_CORE_JUNCTION_TEMP",
        "NOMINAL_CORE_SUPPLY_VOLTAGE",
        "ON_CHIP_BITSTREAM_DECOMPRESSION",
        "OPTIMIZATION_MODE",
        "POWER_BOARD_THERMAL_MODEL",
        "POWER_PRESET_COOLING_SOLUTION",
        "RESERVE_ALL_UNUSED_PINS",
        "RESERVE_ALL_UNUSED_PINS_WEAK_PULLUP",
        "RESERVE_FLASH_NCE_AFTER_CONFIGURATION",
        "RESERVE_PIN",
        "SLEW_RATE",
        "STRATIXIII_CONFIGURATION_SCHEME",
        "STRATIXV_CONFIGURATION_SCHEME",
        "STRATIX_CONFIGURATION_DEVICE",
        "STRATIX_DEVICE_IO_STANDARD",
        "USE_CONFIGURATION_DEVICE",
        "WEAK_PULL_UP_RESISTOR",
    }
)
# Uma atribuição escrita à mão no arquivo de família.
_ASSIGNMENT = re.compile(
    r"set_(?:global|instance)_assignment -name (?P<name>[A-Z0-9_]+) "
    r'(?:"[^"\x00-\x1f\[\]$\\{};]*"|[^\s"\x00-\x1f\[\]$\\{};]+)'
    rf"(?: -to {_TARGET})?"
)


class QuartusValueError(ValueError):
    """Um valor não pode ser entregue ao Quartus."""


def quoted(value: str, what: str) -> str:
    """Escreve um valor entre aspas num arquivo Tcl.

    Parameters
    ----------
    value : str
        O valor.
    what : str
        O que ele é, para a mensagem de erro.

    Returns
    -------
    str
        O valor entre aspas.

    Raises
    ------
    QuartusValueError
        Se está vazio ou tem um caractere que o Tcl interpreta.
    """
    if not value or _TCL.search(value):
        raise QuartusValueError(f"E {what} {value!r}: not allowed in Tcl")
    return f'"{value}"'


def word(value: str, what: str) -> str:
    """Confere um valor escrito sem aspas num arquivo Tcl.

    Parameters
    ----------
    value : str
        O valor.
    what : str
        O que ele é, para a mensagem de erro.

    Returns
    -------
    str
        O mesmo valor.

    Raises
    ------
    QuartusValueError
        Se é recusado por `quoted` ou tem espaço.
    """
    quoted(value, what)
    if _SPACE.search(value):
        raise QuartusValueError(f"E {what} {value!r}: cannot have spaces")
    return value


def clock_node_pattern(value: str, what: str) -> str:
    """Confere o padrão do nó de relógio do PLL de uma família.

    O padrão entra entre chaves num `set` do `.sdc`, onde uma chave, uma
    barra invertida ou uma quebra de linha mudariam o comando.

    Parameters
    ----------
    value : str
        O padrão, com `<instance>` e `[N]` como marcadores.
    what : str
        O que ele é, para a mensagem de erro.

    Returns
    -------
    str
        O mesmo padrão.

    Raises
    ------
    QuartusValueError
        Se está vazio ou tem um caractere fora do nome hierárquico.
    """
    if _NODE_PATTERN.fullmatch(value) is None:
        raise QuartusValueError(
            f"E {what} {value!r}: only letters, digits and "
            "'_ . | ~ : < > [ ] * -' are allowed"
        )
    return value


def port_name(value: str) -> str:
    """Confere o nome de um sinal que recebe uma atribuição (`-to`).

    Parameters
    ----------
    value : str
        `NOME`, `NOME[3]` ou `NOME[*]`.

    Returns
    -------
    str
        O mesmo nome.

    Raises
    ------
    QuartusValueError
        Se não é um desses formatos.
    """
    if _TARGET_ONLY.fullmatch(value) is None:
        raise QuartusValueError(f"E signal {value!r}: not a port name")
    return value


def assignment_line(line: str) -> str:
    """Confere uma linha de atribuição vinda do arquivo de família.

    Parameters
    ----------
    line : str
        A linha.

    Returns
    -------
    str
        A mesma linha.

    Raises
    ------
    QuartusValueError
        Se não é uma única atribuição literal, ou se o nome não está na
        lista de permitidos.
    """
    found = _ASSIGNMENT.fullmatch(line)
    if found is None or found.group("name") not in _FAMILY_NAMES:
        raise QuartusValueError(
            f"E qsf line {line!r}: only one literal assignment with an "
            "allowed name"
        )
    return line


def revision(name: str) -> str:
    """Confere o nome da revisão passado na linha de comando.

    Parameters
    ----------
    name : str
        A revisão do projeto.

    Returns
    -------
    str
        O mesmo nome.

    Raises
    ------
    QuartusValueError
        Se está vazio ou o Quartus o leria como uma opção.
    """
    if not name or name.startswith("-") or "\0" in name:
        raise QuartusValueError(f"E project name {name!r}: not allowed")
    return name


def program_operation(sof: str) -> str:
    """Monta a operação de gravação do `quartus_pgm -o`.

    Parameters
    ----------
    sof : str
        Caminho do `.sof`.

    Returns
    -------
    str
        `p;<caminho>`.

    Raises
    ------
    QuartusValueError
        Se o caminho tem `;` (outra operação), `@` (outro dispositivo)
        ou uma quebra de linha.
    """
    if any(mark in sof for mark in (";", "@", "\n", "\r", "\0")):
        raise QuartusValueError(
            f"E sof file {sof!r}: ';', '@' and line breaks are not allowed"
        )
    return f"p;{sof}"
