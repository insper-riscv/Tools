"""Regra docstring_900: um comentário acima de cada declaração."""

import re
from typing import override

from capstone_rule import LocalRule, Tok, VhdlFile, is_code, scan

_COMMENT = re.compile(r"^\s*--")
_SEPARATOR = re.compile(r"^\s*--\s*(={3,}|-{3,})\s*$")
_STATEMENTS = {
    "signal_declaration.signal_keyword": "signal",
    "constant_declaration.constant_keyword": "constant",
    "variable_declaration.variable_keyword": "variable",
    "alias_declaration.alias_keyword": "alias",
    "subtype_declaration.subtype_keyword": "subtype",
    "full_type_declaration.type_keyword": "type",
}
_OPENS = {
    "generic_clause.open_parenthesis": "generic",
    "port_clause.open_parenthesis": "port",
}
_CLOSES = frozenset(
    {"generic_clause.close_parenthesis", "port_clause.close_parenthesis"}
)


def _elements(tokens: list[Tok]) -> list[tuple[int, str]]:
    """Acha a primeira linha de cada generic e port.

    Parameters
    ----------
    tokens : list of Tok
        Os tokens do arquivo.

    Returns
    -------
    list of tuple of int and str
        A linha e a cláusula (`generic` ou `port`) de cada elemento.
    """
    found: list[tuple[int, str]] = []
    clause = ""
    fresh = False
    for tok in tokens:
        if tok.kind in _OPENS:
            clause, fresh = _OPENS[tok.kind], True
        elif tok.kind in _CLOSES:
            clause = ""
        elif clause and tok.kind == "interface_list.semicolon":
            fresh = True
        elif clause and fresh and is_code(tok):
            found.append((tok.line, clause))
            fresh = False
    return found


def _statements(tokens: list[Tok]) -> list[tuple[int, str]]:
    """Acha a linha de cada declaração escrita como comando.

    Parameters
    ----------
    tokens : list of Tok
        Os tokens do arquivo.

    Returns
    -------
    list of tuple of int and str
        A linha e o tipo de cada declaração.
    """
    return [
        (tok.line, _STATEMENTS[tok.kind])
        for tok in tokens
        if tok.kind in _STATEMENTS
    ]


class rule_docstring_900(LocalRule):
    """Exige um comentário na linha acima de cada declaração.

    Cobre `generic`, `port`, `constant`, `subtype`, `type`, `signal`,
    `alias` e `variable`. Um comentário no fim da linha não conta, nem
    uma linha de separador (CONTRIBUTING, seção 3). Os parâmetros de uma
    função ou procedimento não são declarações para esta regra.
    """

    group = "docstring"
    number = "900"

    @override
    def find(self, vhdl_file: VhdlFile) -> list[tuple[int, str]]:
        """Relata cada declaração sem o comentário acima.

        Parameters
        ----------
        vhdl_file : VhdlFile
            O arquivo que o VSG analisou.

        Returns
        -------
        list of tuple of int and str
            A linha e a mensagem de cada declaração.
        """
        lines = vhdl_file.get_lines()
        tokens = scan(vhdl_file)
        found: list[tuple[int, str]] = []
        for line, kind in sorted(_elements(tokens) + _statements(tokens)):
            above = lines[line - 1] if line > 1 else ""
            if not _COMMENT.match(above) or _SEPARATOR.match(above):
                found.append(
                    (
                        line,
                        f"A declaração de {kind} precisa de um comentário "
                        "próprio na linha acima (CONTRIBUTING, seção 3)",
                    )
                )
        return found
