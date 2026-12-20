"""Converte uma expressão da árvore sintática do GHDL em SystemVerilog.

O IP-XACT escreve toda expressão na sintaxe do SystemVerilog (IEEE Std
1685-2022, cláusula C.6 e Anexo E), e os únicos identificadores que ele
permite são identificadores de parâmetro (regra SCR 5.18). Uma expressão
VHDL do limite de uma porta é, por isso, escrita com os generics como
identificadores. Uma constante de package é reduzida ao seu valor, e uma
construção sem essa forma é recusada, para que o XML nunca diga algo que
o VHDL não diz.
"""

import operator
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import NamedTuple
from xml.etree.ElementTree import Element

from riscv_tools.ipxact.model import ExtractError
from riscv_tools.ipxact.sv_expr import clog2

Index = dict[str, Element]
PICK_ARGUMENTS = 3


class Value(NamedTuple):
    """Uma expressão convertida.

    Parameters
    ----------
    text : str
        O texto em SystemVerilog.
    number : int or None
        O valor, quando a expressão não tem nenhum generic.
    """

    text: str
    number: int | None


def _div(left: int, right: int) -> int:
    """Divide como o VHDL, truncando em direção a zero."""
    quotient = abs(left) // abs(right)
    return quotient if (left < 0) == (right < 0) else -quotient


def _rem(left: int, right: int) -> int:
    """Calcula o resto com o sinal do dividendo (`rem` do VHDL)."""
    return left - right * _div(left, right)


BINARY: dict[str, tuple[str, Callable[[int, int], int]]] = {
    "addition_operator": ("+", operator.add),
    "substraction_operator": ("-", operator.sub),
    "multiplication_operator": ("*", operator.mul),
    "division_operator": ("/", _div),
    "remainder_operator": ("%", _rem),
    "modulus_operator": ("%", operator.mod),
    "exponentiation_operator": ("**", lambda a, b: a**b),
}
UNARY: dict[str, tuple[str, Callable[[int], int]]] = {
    "negation_operator": ("-", operator.neg),
    "identity_operator": ("+", operator.pos),
}
LOGIC: dict[str, tuple[str, Callable[[int, int], int]]] = {
    "and_operator": ("&&", lambda a, b: int(bool(a and b))),
    "or_operator": ("||", lambda a, b: int(bool(a or b))),
    "equality_operator": ("==", lambda a, b: int(a == b)),
    "inequality_operator": ("!=", lambda a, b: int(a != b)),
    "greater_than_operator": (">", lambda a, b: int(a > b)),
    "greater_than_or_equal_operator": (">=", lambda a, b: int(a >= b)),
    "less_than_operator": ("<", lambda a, b: int(a < b)),
    "less_than_or_equal_operator": ("<=", lambda a, b: int(a <= b)),
}
# Funções dos utilitários compartilhados cujo corpo é um laço; as duas
# dão o teto do logaritmo de base 2, que é o `$clog2` de E.5.1.
CLOG2 = frozenset({"log2_ceil", "log2_exact"})
MAX_DEPTH = 16


class Context(NamedTuple):
    """Aquilo a que um nome da expressão pode se referir.

    Parameters
    ----------
    nodes : dict of str to Element
        Todo elemento da árvore que tem um `id`.
    entity : str
        O `id` da entidade cujos generics são os identificadores.
    env : dict of str to Value
        O valor de cada parâmetro formal da função sendo expandida, pelo
        `id` da sua declaração.
    depth : int
        Quantos corpos de função estão sendo expandidos.
    """

    nodes: Index
    entity: str
    env: Mapping[str, Value] = MappingProxyType({})
    depth: int = 0


def target(ctx: Context, element: Element, tag: str) -> Element | None:
    """Segue o `ref` de um filho até o elemento que ele aponta."""
    node = element.find(tag)
    if node is None:
        return None
    return ctx.nodes.get(node.get("ref", ""))


def _where(element: Element) -> str:
    """Descreve o lugar de um elemento no código-fonte."""
    return (
        f"{element.get('file', '?')}:{element.get('line', '?')}:"
        f"{element.get('col', '?')}"
    )


def refuse(element: Element, why: str) -> ExtractError:
    """Cria o erro de uma construção que não pode ser convertida."""
    return ExtractError(f"{_where(element)}: {why}")


def _literal(element: Element) -> Value:
    """Traduz um literal inteiro."""
    number = int(element.get("value", "0").strip())
    return Value(str(number), number)


def _enumeration(element: Element) -> Value:
    """Traduz `true` e `false`, as únicas enumerações aceitas."""
    word = element.get("identifier", "").lower()
    if word in ("true", "false"):
        number = int(word == "true")
        return Value(str(number), number)
    raise refuse(element, f"enumeration literal {word!r} has no form")


def _name(ctx: Context, element: Element) -> Value:
    """Traduz um nome, mantendo o generic e reduzindo a constante."""
    decl = target(ctx, element, "named_entity")
    if decl is None:
        raise refuse(element, "name without a declaration")
    kind = decl.get("kind", "")
    if decl.get("id", "") in ctx.env:
        return ctx.env[decl.get("id", "")]
    if kind == "enumeration_literal":
        return _enumeration(decl)
    if kind == "interface_constant_declaration":
        parent = decl.find("parent")
        if parent is not None and parent.get("ref") == ctx.entity:
            return Value(decl.get("identifier", ""), None)
        raise refuse(element, "constant of a subprogram or another unit")
    if kind == "constant_declaration":
        return _constant(ctx, element, decl)
    raise refuse(element, f"name of a {kind} in a limit")


def _constant(ctx: Context, element: Element, decl: Element) -> Value:
    """Reduz uma constante de package ao seu valor."""
    default = decl.find("default_value")
    if default is None:
        raise refuse(element, "deferred constant has no value to fold")
    value = render(ctx, default)
    if value.number is None:
        raise refuse(element, "constant that depends on a generic")
    return value


def _choose(cond: Value, yes: Value, no: Value) -> Value:
    """Traduz uma expressão condicional, reduzida se a condição for."""
    if cond.number is not None:
        return yes if cond.number else no
    return Value(f"({cond.text} ? {yes.text} : {no.text})", None)


def _statements(ctx: Context, chain: list[Element]) -> Value:
    """Traduz os comandos do corpo de uma função em uma expressão.

    Um corpo é um `return`, ou um `if` sem `else` cujo ramo retorna e
    que é seguido do resto do corpo. Uma asserção é uma precondição e
    não muda o valor.
    """
    for position, statement in enumerate(chain):
        if statement.get("kind") == "assertion_statement":
            continue
        return _statement(ctx, statement, chain[position + 1 :])
    raise refuse(chain[-1] if chain else _EMPTY, "function without a return")


def _statement(ctx: Context, statement: Element, rest: list[Element]) -> Value:
    """Traduz um `return`, ou um `if` e o resto do corpo."""
    kind = statement.get("kind", "")
    if kind == "return_statement":
        return render(ctx, _operand(statement, "expression"))
    if kind == "if_statement" and statement.find("else_clause") is None:
        branch = statement.find("sequential_statement_chain")
        cond = render(ctx, _operand(statement, "condition"))
        then = _statements(ctx, [] if branch is None else list(branch))
        return _choose(cond, then, _statements(ctx, rest))
    raise refuse(statement, f"statement {kind} cannot be expanded")


_EMPTY = Element("none")


def _expand(ctx: Context, element: Element, decl: Element) -> Value:
    """Desdobra a chamada a função cujo corpo são poucos retornos."""
    if ctx.depth >= MAX_DEPTH:
        raise refuse(element, "function calls nested too deep")
    body = ctx.nodes.get(f"body:{decl.get('id', '')}")
    formals = decl.findall("interface_declaration_chain/el")
    actuals = element.findall("parameter_association_chain/el/actual")
    if body is None or len(formals) != len(actuals):
        raise refuse(element, "call of a function with no body to expand")
    env = {
        formal.get("id", ""): render(ctx, actual)
        for formal, actual in zip(formals, actuals, strict=True)
    }
    inner = ctx._replace(env=env, depth=ctx.depth + 1)
    chain = body.find("sequential_statement_chain")
    return _statements(inner, [] if chain is None else list(chain))


def _call(ctx: Context, element: Element) -> Value:
    """Traduz chamada a `pick`, a `$clog2` ou a função desdobrada."""
    decl = target(ctx, element, "implementation")
    name = "" if decl is None else decl.get("identifier", "").lower()
    actuals = element.findall("parameter_association_chain/el/actual")
    if decl is None:
        raise refuse(element, "call without a declaration")
    if name == "pick" and len(actuals) == PICK_ARGUMENTS:
        return _choose(*(render(ctx, node) for node in actuals))
    if name in CLOG2 and len(actuals) == 1:
        arg = render(ctx, actuals[0])
        if arg.number is not None:
            number = clog2(arg.number)
            return Value(str(number), number)
        return Value(f"$clog2({arg.text})", None)
    return _expand(ctx, element, decl)


def _binary(ctx: Context, element: Element) -> Value:
    """Traduz um operador aritmético de dois operandos."""
    sign, func = BINARY[element.get("kind", "")]
    left = render(ctx, _operand(element, "left"))
    right = render(ctx, _operand(element, "right"))
    if left.number is not None and right.number is not None:
        number = func(left.number, right.number)
        return Value(str(number), number)
    if element.get("kind") == "modulus_operator":
        return Value(_floored(left.text, right.text), None)
    return Value(f"({left.text} {sign} {right.text})", None)


def _floored(left: str, right: str) -> str:
    """Escreve o `mod` do VHDL com o resto do SystemVerilog.

    `%` segue o sinal do dividendo, e `mod` o do divisor.
    """
    return f"((({left} % {right}) + {right}) % {right})"


def _unary(ctx: Context, element: Element) -> Value:
    """Traduz um sinal."""
    sign, func = UNARY[element.get("kind", "")]
    inner = render(ctx, _operand(element, "operand"))
    if inner.number is not None:
        number = func(inner.number)
        return Value(str(number), number)
    return Value(f"({sign}{inner.text})", None)


def _logic(ctx: Context, element: Element) -> Value:
    """Traduz um operador booleano ou relacional."""
    sign, func = LOGIC[element.get("kind", "")]
    left = render(ctx, _operand(element, "left"))
    right = render(ctx, _operand(element, "right"))
    if left.number is not None and right.number is not None:
        number = func(left.number, right.number)
        return Value(str(number), number)
    return Value(f"({left.text} {sign} {right.text})", None)


def _operand(element: Element, tag: str) -> Element:
    """Pega o filho operando de um operador."""
    node = element.find(tag)
    if node is None:
        raise refuse(element, f"operator without {tag}")
    return node


def _paren(ctx: Context, element: Element) -> Value:
    """Traduz uma expressão entre parênteses no seu conteúdo."""
    return render(ctx, _operand(element, "expression"))


def _render_kind(ctx: Context, element: Element, kind: str) -> Value | None:
    """Traduz os tipos que têm tratador próprio, ou devolve None."""
    if kind == "integer_literal":
        return _literal(element)
    if kind == "enumeration_literal":
        return _enumeration(element)
    handler = _HANDLERS.get(kind)
    return None if handler is None else handler(ctx, element)


_HANDLERS: dict[str, Callable[[Context, Element], Value]] = {
    "simple_name": _name,
    "selected_name": _name,
    "parenthesis_expression": _paren,
    "function_call": _call,
    **dict.fromkeys(BINARY, _binary),
    **dict.fromkeys(UNARY, _unary),
    **dict.fromkeys(LOGIC, _logic),
}


def render(ctx: Context, element: Element) -> Value:
    """Traduz uma expressão da árvore sintática.

    Parameters
    ----------
    ctx : Context
        O índice da árvore e a entidade.
    element : Element
        O nó da expressão.

    Returns
    -------
    Value
        O texto em SystemVerilog e o valor quando ela é constante.

    Raises
    ------
    ExtractError
        Se a expressão usa uma construção sem forma em SystemVerilog.
    """
    kind = element.get("kind", "")
    rendered = _render_kind(ctx, element, kind)
    if rendered is None:
        raise refuse(element, f"expression of kind {kind} has no form")
    return rendered
