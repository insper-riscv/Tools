"""Avalia as expressões aritméticas de um arquivo de mapa de memória."""

import ast
import operator
import re
from collections.abc import Callable

_BINARY: dict[type, Callable[[int, int], int]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
}


_UNITS = {"k": 1024, "m": 1024 * 1024}


_LOG_FUNCTIONS = frozenset({"log2", "clog2"})


def evaluate(expr: str | int, names: dict[str, int] | None = None) -> int:
    """Avalia um número ou uma expressão aritmética.

    A expressão usa os símbolos do mapa.

    Parameters
    ----------
    expr : str or int
        Um número em qualquer das notações aceitas, ou uma expressão.
    names : dict of {str: int}, optional
        Símbolos, com ponto como em `RAM.base`.

    Returns
    -------
    int
        O valor.

    Raises
    ------
    ValueError
        Se a expressão for malformada, nomear um símbolo desconhecido,
        usar uma operação sem suporte ou tiver divisão inexata.
    """
    if isinstance(expr, bool):
        raise ValueError(f"a boolean is not a number: {expr!r}")
    if isinstance(expr, int):
        return expr
    table = {k.replace(".", "__"): v for k, v in (names or {}).items()}
    text = re.sub(
        r"(\d+)#([0-9A-Fa-f_]+)#",
        lambda m: str(int(m.group(2).replace("_", ""), int(m.group(1)))),
        expr.strip(),
    )
    text = re.sub(r"\b(0[xX][0-9a-fA-F]+|\d+)[uUlL]+\b", r"\1", text)
    text = re.sub(
        r"\b(0[xX][0-9a-fA-F]+|\d+)([kKmM])\b",
        lambda m: f"({m.group(1)}*{_UNITS[m.group(2).lower()]})",
        text,
    )
    text = re.sub(r"([A-Za-z_]\w*)\.(\w+)", r"\1__\2", text)
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"cannot parse {expr!r}") from exc
    return _eval_node(tree.body, table, expr)


def _log2(func: str, value: int, source: str) -> int:
    """Calcula `log2` (exato) ou `clog2` (arredondado para cima).

    Parameters
    ----------
    func : str
        `log2` ou `clog2`.
    value : int
        O argumento.
    source : str
        O texto original, para as mensagens de erro.

    Returns
    -------
    int
        O logaritmo.

    Raises
    ------
    ValueError
        Se `value` não for positivo, ou o `log2` receber o que não é
        potência de dois.
    """
    if value <= 0:
        raise ValueError(f"{func} of a non positive value in {source!r}")
    if func == "clog2":
        return (value - 1).bit_length()
    if value & (value - 1):
        raise ValueError(f"log2 of a non power of two in {source!r}")
    return value.bit_length() - 1


def _eval_node(node: ast.expr, table: dict[str, int], source: str) -> int:
    """Avalia um nó de uma expressão analisada.

    Parameters
    ----------
    node : ast.expr
        O nó.
    table : dict of {str: int}
        Símbolos, com os pontos trocados por sublinhado duplo.
    source : str
        O texto original, para as mensagens de erro.

    Returns
    -------
    int
        O valor do nó.

    Raises
    ------
    ValueError
        Num símbolo desconhecido, numa operação sem suporte ou numa
        divisão inexata.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        raise ValueError(f"a boolean is not a number: {source!r}")
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if isinstance(node, ast.Name):
        return _eval_name(node, table)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_node(node.operand, table, source)
    if isinstance(node, ast.BinOp):
        return _eval_binop(node, table, source)
    if isinstance(node, ast.Call):
        return _eval_call(node, table, source)
    raise ValueError(f"unsupported expression {source!r}")


def _eval_name(node: ast.Name, table: dict[str, int]) -> int:
    """Procura um símbolo.

    Parameters
    ----------
    node : ast.Name
        O nó do símbolo.
    table : dict of {str: int}
        Símbolos, com os pontos trocados por sublinhado duplo.

    Returns
    -------
    int
        O valor do símbolo.

    Raises
    ------
    ValueError
        Se o símbolo for desconhecido.
    """
    if node.id not in table:
        raise ValueError(f"unknown symbol {node.id.replace('__', '.')!r}")
    return table[node.id]


def _eval_binop(node: ast.BinOp, table: dict[str, int], source: str) -> int:
    """Avalia uma operação binária.

    Parameters
    ----------
    node : ast.BinOp
        O nó da operação.
    table : dict of {str: int}
        Símbolos, com os pontos trocados por sublinhado duplo.
    source : str
        O texto original, para as mensagens de erro.

    Returns
    -------
    int
        O valor da operação.

    Raises
    ------
    ValueError
        Num operador sem suporte ou numa divisão inexata.
    """
    left = _eval_node(node.left, table, source)
    right = _eval_node(node.right, table, source)
    if type(node.op) in _BINARY:
        return _BINARY[type(node.op)](left, right)
    if isinstance(node.op, ast.Div):
        if right == 0 or left % right:
            raise ValueError(f"inexact division in {source!r}")
        return left // right
    raise ValueError(f"unsupported expression {source!r}")


def _eval_call(node: ast.Call, table: dict[str, int], source: str) -> int:
    """Avalia uma chamada `log2` ou `clog2`.

    Parameters
    ----------
    node : ast.Call
        O nó da chamada.
    table : dict of {str: int}
        Símbolos, com os pontos trocados por sublinhado duplo.
    source : str
        O texto original, para as mensagens de erro.

    Returns
    -------
    int
        O valor da chamada.

    Raises
    ------
    ValueError
        Se a chamada não for `log2`/`clog2` de um argumento.
    """
    if (
        isinstance(node.func, ast.Name)
        and node.func.id in _LOG_FUNCTIONS
        and len(node.args) == 1
    ):
        return _log2(
            node.func.id, _eval_node(node.args[0], table, source), source
        )
    raise ValueError(f"unsupported expression {source!r}")
