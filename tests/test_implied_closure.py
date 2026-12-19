"""Extensões implícitas: o fechamento é transitivo e chega ao boot."""

import pytest
from support import check_equal, check_in

from riscv_tools.extensions.combine import closure
from riscv_tools.extensions.table import Extension, Table
from riscv_tools.memory_map import profile
from riscv_tools.memory_map.boot_config import render_boot_config


def _row(name: str, *implies: str) -> Extension:
    """Return a table row that only has a name and what it implies."""
    return Extension(
        name=name,
        constant=f"ISA_{name}",
        section="base",
        comment="",
        rank=0,
        switch=f"isa_{name.lower()}",
        implies=implies,
    )


def test_closure_follows_two_hops() -> None:
    """A turns B on, B turns C on, so A turns C on."""
    table = Table((_row("A", "B"), _row("B", "C"), _row("C")))
    check_equal(closure(["A"], table), {"A", "B", "C"})


def test_with_implied_follows_two_hops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The order of the implications does not matter."""
    monkeypatch.setattr(profile, "_IMPLIED", (("b", "c"), ("a", "b")))
    check_equal(
        profile.with_implied({"a": True}), {"a": True, "b": True, "c": True}
    )


@pytest.mark.parametrize(
    ("core", "members"),
    [
        ("rv32i_zicsr_zce", ("ZCA", "ZCB", "ZCMP", "ZCMT", "ZCE")),
        ("rv32ib", ("B", "ZBA", "ZBB", "ZBS")),
        ("rv32i_zbc", ("ZBC", "ZBKC")),
        ("rv32im", ("M", "ZMMUL")),
    ],
)
def test_boot_config_turns_on_what_a_group_carries(
    core: str, members: tuple[str, ...]
) -> None:
    """The boot memory sees every extension that the core has."""
    header = render_boot_config({"profile": core, "boot": {}}, "x.yaml")
    for name in members:
        check_in(f"#define RV_ISA_{name} 1\n", header)
