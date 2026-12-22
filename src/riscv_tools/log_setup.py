"""Nível dos registros de diagnóstico da linha de comando.

A saída de um comando (o que ele imprime como resultado) não passa por
aqui: ela continua no `stdout`. Os registros de diagnóstico, como o
programa externo que vai rodar, vão pelo `logging` para o `stderr`, e
`-v` e `-q` escolhem quantos aparecem.
"""

import logging
import sys

ROOT = "riscv_tools"
_LEVELS = (logging.ERROR, logging.WARNING, logging.INFO, logging.DEBUG)
_DEFAULT = 1


def level_for(verbose: int, quiet: int) -> int:
    """Escolhe o nível a partir das opções `-v` e `-q`.

    Parameters
    ----------
    verbose : int
        Quantas vezes `-v` apareceu.
    quiet : int
        Quantas vezes `-q` apareceu.

    Returns
    -------
    int
        `WARNING` sem opção, `INFO` com um `-v`, `DEBUG` com dois ou
        mais e `ERROR` com `-q`.
    """
    index = min(max(_DEFAULT + verbose - quiet, 0), len(_LEVELS) - 1)
    return _LEVELS[index]


def configure(verbose: int = 0, quiet: int = 0) -> int:
    """Liga os registros do pacote ao `stderr` no nível pedido.

    Parameters
    ----------
    verbose : int
        Quantas vezes `-v` apareceu.
    quiet : int
        Quantas vezes `-q` apareceu.

    Returns
    -------
    int
        O nível escolhido.
    """
    level = level_for(verbose, quiet)
    logger = logging.getLogger(ROOT)
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("riscv-tools: %(message)s"))
        logger.addHandler(handler)
    return level
