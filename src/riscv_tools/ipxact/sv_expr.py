"""Avalia o subconjunto inteiro do SystemVerilog usado nos IP-XACT.

A IEEE Std 1685-2022 escreve toda expressão na sintaxe do SystemVerilog
(Anexo E) e exige que ela seja bem formada (SCR 5.17), que cite apenas
parâmetros existentes (SCR 5.18) e que não se refira a si mesma
(SCR 5.19). O subconjunto é o que a extração produz, com literais
inteiros e com tamanho, nomes de parâmetro, parênteses, os operadores
aritméticos, relacionais e lógicos, o operador condicional e `$clog2`
(E.5.1).
"""

import operator
import re
from collections.abc import Callable, Iterator, Mapping


def _div(left: int, right: int) -> int:
    """Divide como o SystemVerilog, truncando em direção a zero."""
    quotient = abs(left) // abs(right)
    return quotient if (left < 0) == (right < 0) else -quotient


def clog2(value: int) -> int:
    """Dá o `$clog2` de um valor (IEEE Std 1800, 20.8.1), e 0 dá 0."""
    return max(value - 1, 0).bit_length()


def _power(base: int, exponent: int) -> int:
    """Eleva como o SystemVerilog (IEEE Std 1800, tabela 11-4)."""
    if exponent >= 0:
        return base**exponent
    if base == 0:
        raise ExpressionError("zero to a negative power has no value")
    if base in (1, -1):
        return base if exponent % 2 else 1
    return 0


TOKEN = re.compile(
    r"\s*(?:(\d+'[sS]?[bBoOdDhH][0-9a-fA-F_]+)|(\d+)"
    r"|(\$clog2|[A-Za-z_]\w*)|(\*\*|&&|\|\||==|!=|<=|>=|[-+*/%()<>?:]))"
)
BASES = {"b": 2, "o": 8, "d": 10, "h": 16}
LEVELS: tuple[dict[str, Callable[[int, int], int]], ...] = (
    {"||": lambda a, b: int(bool(a or b))},
    {"&&": lambda a, b: int(bool(a and b))},
    {
        "==": lambda a, b: int(a == b),
        "!=": lambda a, b: int(a != b),
    },
    {
        "<": lambda a, b: int(a < b),
        "<=": lambda a, b: int(a <= b),
        ">": lambda a, b: int(a > b),
        ">=": lambda a, b: int(a >= b),
    },
    {"+": operator.add, "-": operator.sub},
    {
        "*": operator.mul,
        "/": _div,
        "%": lambda a, b: a - b * _div(a, b),
    },
)


class ExpressionError(ValueError):
    """Expressão malformada ou que não pode ser avaliada."""


def _tokens(text: str) -> list[str]:
    """Divide uma expressão em tokens.

    Raises
    ------
    ExpressionError
        Se um caractere não pertence a nenhum token.
    """
    found: list[str] = []
    position = 0
    stripped = text.rstrip()
    while position < len(stripped):
        match = TOKEN.match(stripped, position)
        if match is None:
            raise ExpressionError(f"unexpected character in {text!r}")
        found.append(match.group().strip())
        position = match.end()
    return found


def identifiers(text: str) -> Iterator[str]:
    """Lista os nomes que uma expressão usa.

    Parameters
    ----------
    text : str
        A expressão.

    Yields
    ------
    str
        Cada identificador, na ordem em que aparece.
    """
    for token in _tokens(text):
        if re.fullmatch(r"[A-Za-z_]\w*", token):
            yield token


def _sized(token: str) -> int:
    """Lê um literal com tamanho, como `8'hFF`."""
    _, _, rest = token.partition("'")
    rest = rest.lstrip("sS")
    try:
        return int(rest[1:].replace("_", ""), BASES[rest[0].lower()])
    except ValueError as error:
        raise ExpressionError(
            f"literal {token!r} has a wrong digit"
        ) from error


class _Parser:
    """Avaliador de descida recursiva sobre os tokens.

    A avaliação começa no primeiro token.

    Parameters
    ----------
    tokens : list of str
        Os tokens da expressão.
    lookup : Callable
        Dá o valor de um nome de parâmetro.
    """

    def __init__(
        self, tokens: list[str], lookup: Callable[[str], int]
    ) -> None:
        self.tokens = tokens
        self.lookup = lookup
        self.position = 0

    def peek(self) -> str:
        """Dá o próximo token, ou uma string vazia no fim."""
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return ""

    def take(self, expected: str | None = None) -> str:
        """Consome o próximo token, que deve ser o esperado."""
        token = self.peek()
        if not token or (expected is not None and token != expected):
            raise ExpressionError(f"expected {expected or 'a token'}")
        self.position += 1
        return token

    def ternary(self) -> int:
        """Analisa o operador condicional."""
        cond = self.binary(0)
        if self.peek() != "?":
            return cond
        self.take("?")
        yes = self.ternary()
        self.take(":")
        no = self.ternary()
        return yes if cond else no

    def binary(self, level: int) -> int:
        """Analisa um nível binário associativo à esquerda."""
        if level == len(LEVELS):
            return self.power()
        value = self.binary(level + 1)
        while self.peek() in LEVELS[level]:
            func = LEVELS[level][self.take()]
            value = func(value, self.binary(level + 1))
        return value

    def power(self) -> int:
        """Analisa o operador de potência, associativo à direita."""
        base = self.unary()
        if self.peek() == "**":
            self.take()
            return _power(base, self.power())
        return base

    def unary(self) -> int:
        """Analisa um sinal."""
        if self.peek() in ("-", "+"):
            sign = self.take()
            value = self.unary()
            return -value if sign == "-" else value
        return self.atom()

    def atom(self) -> int:
        """Analisa um literal, um nome ou um parêntese."""
        item = self.take()
        if item == "$clog2":
            self.take("(")
            value = self.ternary()
            self.take(")")
            return clog2(value)
        if item == "(":
            value = self.ternary()
            self.take(")")
            return value
        if "'" in item:
            return _sized(item)
        if item.isdigit():
            return int(item)
        if re.fullmatch(r"[A-Za-z_]\w*", item):
            return self.lookup(item)
        raise ExpressionError(f"unexpected {item!r}")


def evaluate(text: str, lookup: Callable[[str], int]) -> int:
    """Avalia uma expressão.

    Parameters
    ----------
    text : str
        A expressão.
    lookup : Callable
        Dá o valor de um nome de parâmetro e lança `ExpressionError`
        para um nome que não existe ou cujo valor é circular.

    Returns
    -------
    int
        O valor.

    Raises
    ------
    ExpressionError
        Se a expressão é malformada ou não pode ser avaliada.
    """
    parser = _Parser(_tokens(text), lookup)
    try:
        value = parser.ternary()
    except (ZeroDivisionError, OverflowError) as error:
        raise ExpressionError(f"{text!r}: {error}") from error
    if parser.peek():
        raise ExpressionError(f"{text!r}: trailing {parser.peek()!r}")
    return value


def evaluate_with(text: str, names: Mapping[str, int]) -> int:
    """Avalia uma expressão cujos nomes têm valores conhecidos."""

    def lookup(name: str) -> int:
        if name not in names:
            raise ExpressionError(f"{name!r} is not a parameter")
        return names[name]

    return evaluate(text, lookup)
