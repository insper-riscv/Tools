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
_TARGET = r"[A-Za-z_][A-Za-z0-9_]*(?:\[(?:\d+|\*)\])?"
_TARGET_ONLY = re.compile(_TARGET)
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
        Se não é uma única atribuição literal, ou se atribui um script.
    """
    found = _ASSIGNMENT.fullmatch(line)
    if found is None or "SCRIPT" in found.group("name"):
        raise QuartusValueError(
            f"E qsf line {line!r}: only one literal assignment, no script"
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
