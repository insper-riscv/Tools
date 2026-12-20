"""Regra header_900: o arquivo abre com o bloco de cabeçalho."""

import re
from typing import override

from capstone_rule import LocalRule, VhdlFile

_BAR = re.compile(r"^--\s?=+\s*$")
_COMMENT = re.compile(r"^\s*--")


def _closes(lines: list[str]) -> bool:
    """Diz se o bloco de comentário que segue é um cabeçalho.

    Parameters
    ----------
    lines : list of str
        As linhas depois da barra de abertura.

    Returns
    -------
    bool
        True quando uma barra de fechamento vem depois de pelo menos uma
        linha de texto, sem nada além de comentários no meio.
    """
    body = 0
    for line in lines:
        if _BAR.match(line):
            return body > 0
        if not _COMMENT.match(line):
            return False
        body += bool(line.strip().removeprefix("--").strip())
    return False


class rule_header_900(LocalRule):
    """Exige o bloco de cabeçalho no topo do arquivo.

    O bloco é uma linha de `=`, a descrição em português e uma linha de
    `=` de fechamento, de qualquer largura (CONTRIBUTING, seção 3).
    """

    group = "header"
    number = "900"

    @override
    def find(self, vhdl_file: VhdlFile) -> list[tuple[int, str]]:
        """Relata um arquivo cujas primeiras linhas não são o cabeçalho.

        Parameters
        ----------
        vhdl_file : VhdlFile
            O arquivo que o VSG analisou.

        Returns
        -------
        list of tuple of int and str
            Uma violação na linha 1 quando falta o cabeçalho.
        """
        lines = vhdl_file.get_lines()[1:]
        if lines and _BAR.match(lines[0]) and _closes(lines[1:]):
            return []
        return [
            (
                1,
                "O arquivo deve abrir com o cabeçalho: uma linha de `=`, "
                "a descrição em português e uma linha de `=` de "
                "fechamento (CONTRIBUTING, seção 3)",
            )
        ]
