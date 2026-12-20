"""Testes do avaliador de expressões SystemVerilog do ipxact."""

import pytest
from support import check_equal

from riscv_tools.ipxact.sv_expr import (
    ExpressionError,
    evaluate_with,
    identifiers,
)

NAMES = {"data_width": 8, "n": 5, "flag": 1}


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("7", 7),
        ("(data_width - 1)", 7),
        ("((2 ** n) - 1)", 31),
        ("2 ** 3 ** 2", 512),
        ("-3 + 5", 2),
        ("7 / 2", 3),
        ("-7 / 2", -3),
        ("-7 % 3", -1),
        ("(flag ? 10 : 20)", 10),
        ("(n > 4 && flag == 1)", 1),
        ("(n < 4 || flag != 1)", 0),
        ("8'hFF", 255),
        ("4'b1010", 10),
        ("1'b0", 0),
        ("$clog2(n) + $clog2(1)", 3),
        ("$clog2(data_width)", 3),
    ],
)
def test_evaluate(text: str, value: int) -> None:
    """O avaliador segue a precedência do SystemVerilog."""
    check_equal(evaluate_with(text, NAMES), value)


@pytest.mark.parametrize(
    "text", ["", "1 +", "(1", "1 2", "unknown", "3 $ 4", "1 / 0"]
)
def test_malformed(text: str) -> None:
    """Uma expressão malformada ou sem solução é recusada."""
    with pytest.raises(ExpressionError):
        evaluate_with(text, NAMES)


def test_identifiers() -> None:
    """Os nomes de uma expressão saem na ordem em que aparecem."""
    check_equal(
        list(identifiers("(a_1 + b) * 8'hFF - a_1")), ["a_1", "b", "a_1"]
    )


@pytest.mark.parametrize("text", ["8'b2", "3'o8", "8'dA", "4'b_"])
def test_a_digit_outside_the_base(text: str) -> None:
    """Um dígito errado é erro de expressão, não uma queda."""
    with pytest.raises(ExpressionError, match="literal"):
        evaluate_with(text, NAMES)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("2 ** -1", 0),
        ("(-3) ** -2", 0),
        ("1 ** -5", 1),
        ("(-1) ** -3", -1),
        ("(-1) ** -2", 1),
        ("$clog2(0)", 0),
    ],
)
def test_integer_results(text: str, value: int) -> None:
    """Um expoente negativo segue a IEEE 1800, tabela 11-4."""
    result = evaluate_with(text, NAMES)
    check_equal(result, value)
    check_equal(type(result), int)


def test_zero_to_a_negative_power() -> None:
    """Não há valor, logo a expressão é recusada."""
    with pytest.raises(ExpressionError, match="zero"):
        evaluate_with("0 ** -1", NAMES)
