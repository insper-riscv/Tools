"""Base comum das regras locais do VSG do projeto.

O VSG carrega cada arquivo desta pasta como um módulo de topo, então as
regras importam este auxiliar pelo nome simples e nunca importam mais
nada de `riscv_tools`, já que o VSG pode rodar num ambiente próprio.
"""

from typing import Any, NamedTuple, Protocol, override

from vsg import rule, violation

_NOT_CODE = frozenset(
    {"whitespace", "carriage_return", "blank_line", "comment"}
)


class VhdlFile(Protocol):
    """A parte do objeto de arquivo do VSG que as regras leem."""

    lAllObjects: list[Any]

    def get_lines(self) -> list[str]:
        """Lista as linhas do arquivo, com a primeira posição vazia."""
        ...


class Place:
    """Onde fica uma violação, no formato que o VSG pede.

    Parameters
    ----------
    position : int
        A posição do primeiro token no arquivo.
    line : int
        A linha do primeiro token.
    items : list of Any
        Os tokens da violação.
    """

    def __init__(self, position: int, line: int, items: list[Any]) -> None:
        self.position = position
        self.line = line
        self.items = items

    def get_tokens(self) -> list[Any]:
        """Lista os tokens da violação."""
        return self.items

    def get_start_index(self) -> int:
        """Dá a posição do primeiro token no arquivo."""
        return self.position

    def get_line_number(self) -> int:
        """Dá a linha do primeiro token."""
        return self.line

    def get_token_value(self) -> None:
        """Não dá valor nenhum: as regras nunca corrigem."""
        return


class Tok(NamedTuple):
    """Um token do arquivo com a linha em que está.

    Attributes
    ----------
    position : int
        A posição do token na lista de tokens do arquivo.
    line : int
        A linha do token, a partir de 1.
    kind : str
        A classe VSG do token, como `<módulo>.<classe>`.
    value : str
        O texto do token em minúsculas.
    """

    position: int
    line: int
    kind: str
    value: str


def scan(vhdl_file: VhdlFile) -> list[Tok]:
    """Lista os tokens de um arquivo analisado, com as linhas.

    Parameters
    ----------
    vhdl_file : VhdlFile
        O arquivo que o VSG analisou.

    Returns
    -------
    list of Tok
        Todos os tokens na ordem do arquivo.
    """
    found: list[Tok] = []
    line = 1
    for index, item in enumerate(vhdl_file.lAllObjects):
        kind = type(item).__module__.rsplit(".", 1)[-1]
        kind += "." + type(item).__name__
        found.append(Tok(index, line, kind, str(item.get_value()).lower()))
        if kind == "parser.carriage_return":
            line += 1
    return found


def is_code(tok: Tok) -> bool:
    """Distingue um token de código de espaços e comentários.

    Parameters
    ----------
    tok : Tok
        O token.

    Returns
    -------
    bool
        False para espaços, quebras de linha, linhas em branco e
        comentários.
    """
    return tok.kind.rsplit(".", 1)[-1] not in _NOT_CODE


class LocalRule(rule.Rule):
    """Uma regra do projeto: acha problemas, mas nunca os corrige.

    As subclasses definem `group` e `number` (a regra é
    `<group>_<number>`) e implementam `find`, que devolve pares
    `(linha, mensagem)`. A regra é nomeada pelo grupo e posta na
    primeira fase.
    """

    group = ""
    number = ""

    def __init__(self) -> None:
        super().__init__()
        self.name = self.group
        self.identifier = self.number
        self.unique_id = f"{self.group}_{self.number}"
        self.phase = 1
        self.fixable = False

    def find(self, vhdl_file: VhdlFile) -> list[tuple[int, str]]:
        """Acha as violações da regra.

        Parameters
        ----------
        vhdl_file : VhdlFile
            O arquivo que o VSG analisou.

        Returns
        -------
        list of tuple of int and str
            A linha e a mensagem de cada violação.
        """
        raise NotImplementedError

    @override
    def analyze(self, oFile: VhdlFile) -> None:
        """Registra as violações da regra no arquivo.

        Parameters
        ----------
        oFile : VhdlFile
            O arquivo que o VSG analisou.
        """
        found = self.find(oFile)
        if not found:
            return
        first: dict[int, Tok] = {}
        for tok in scan(oFile):
            first.setdefault(tok.line, tok)
        for line, message in found:
            # Um arquivo vazio não tem token algum.
            tok = first.get(line) or next(iter(first.values()), None)
            position = 0 if tok is None else tok.position
            items = oFile.lAllObjects[position : position + 1]
            at = Place(position, line, items)
            self.add_violation(violation.New(line, at, message))
