"""Regra port_map_900: toda associação de port map é por nome."""

from typing import override

from capstone_rule import LocalRule, Tok, VhdlFile, is_code, scan

_MESSAGE = "Associe a porta pelo nome, `i_x => sinal` (CONTRIBUTING, seção 1)"


def _associations(tokens: list[Tok]) -> list[list[Tok]]:
    """Separa os `port map` do arquivo nas associações deles.

    Parameters
    ----------
    tokens : list of Tok
        Os tokens do arquivo.

    Returns
    -------
    list of list of Tok
        Os tokens de código de cada associação de cada `port map`.
    """
    groups: list[list[Tok]] = []
    current: list[list[Tok]] | None = None
    for tok in tokens:
        if tok.kind == "port_map_aspect.open_parenthesis":
            current = [[]]
        elif current is None:
            continue
        elif tok.kind == "port_map_aspect.close_parenthesis":
            groups.extend(current)
            current = None
        elif tok.kind == "association_list.comma":
            current.append([])
        elif is_code(tok):
            current[-1].append(tok)
    return groups


class rule_port_map_900(LocalRule):
    """Exige que as associações de `port map` sejam por nome.

    Cada associação é `i_porta => sinal`; a forma posicional `sinal` é
    proibida (CONTRIBUTING, seção 1).
    """

    group = "port_map"
    number = "900"

    @override
    def find(self, vhdl_file: VhdlFile) -> list[tuple[int, str]]:
        """Relata cada associação posicional de um `port map`.

        Parameters
        ----------
        vhdl_file : VhdlFile
            O arquivo que o VSG analisou.

        Returns
        -------
        list of tuple of int and str
            A linha e a mensagem de cada associação posicional.
        """
        return [
            (association[0].line, _MESSAGE)
            for association in _associations(scan(vhdl_file))
            if association
            and all(
                tok.kind != "association_element.assignment"
                for tok in association
            )
        ]
