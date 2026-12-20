"""Testes do limite de pilha de uma simulação."""

import resource

import pytest
from support import check_equal

from riscv_tools.sim_runner.memories import raise_stack_limit


def test_the_stack_limit_goes_up_to_the_hard_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O limite flexível da pilha vira o limite rígido."""
    asked: list[tuple[int, tuple[int, int]]] = []

    def limits(_kind: int) -> tuple[int, int]:
        return (8, 64)

    def keep(kind: int, pair: tuple[int, int]) -> None:
        asked.append((kind, pair))

    monkeypatch.setattr(resource, "getrlimit", limits)
    monkeypatch.setattr(resource, "setrlimit", keep)
    raise_stack_limit()
    check_equal(asked, [(resource.RLIMIT_STACK, (64, 64))])
