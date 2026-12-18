"""Extensões sem hardware, grupos, parâmetros e perfis por regra."""

from dataclasses import replace
from pathlib import Path

import pytest
from support import check, check_equal, check_in

from riscv_tools import profiles
from riscv_tools.extensions import TABLE
from riscv_tools.extensions.combine import canonical
from riscv_tools.extensions.parameters import check_values
from riscv_tools.extensions.sync import edits_of
from riscv_tools.extensions.table import Extension, RiscvProfile, Table
from riscv_tools.extensions.vhdl import (
    constant_of,
    misa_lines,
    profile_asserts,
)
from riscv_tools.memory_map.core_profile import legacy_to_core
from riscv_tools.memory_map.march import LIBRARY_CHOICES, march_of, multilib_of
from riscv_tools.multilib.requests import of_spec

_MATRIX = (
    "bases:\n  - {name: rv32i, config: {RVE: false}}\n"
    "extensions:\n  - {name: Zicsr,    config_key: ISA_ZICSR}\n"
    "mutually_exclusive:\n  - [Zicsr, Zicntr]\n"
)
# Linhas que o teste marca como sem hardware; a tabela não as tem.
_PLANNED = (
    "Zcmt",
    "Zce",
)
# Muito além do que uma expansão completa listaria num teste.
_SAMPLE = 200
# Mais que a amostra do `-march` e menos que a matriz inteira.
_SAMPLE_BOUND = 400


def _marked(row: Extension) -> Extension:
    return row._replace(planned=row.name in _PLANNED)


def _delivered(row: Extension) -> Extension:
    return row._replace(planned=False)


def _all_delivered() -> Table:
    """Monta a tabela como fica quando todo o hardware existir."""
    rows = tuple(_delivered(e) for e in TABLE.extensions)
    return replace(TABLE, extensions=rows)


def _spec(tmp_path: Path, table: Table) -> profiles.Spec:
    """Escreve e lê a matriz de perfis que o Core teria."""
    (tmp_path / "paths.yaml").write_text("repository: Core\n", "utf-8")
    (tmp_path / "profiles").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src/Zicsr").mkdir()
    (tmp_path / "src/Zicsr/boot.inc").write_text("", "utf-8")
    edit = edits_of(tmp_path, table)["profiles/matrix.yaml"]
    matrix = tmp_path / "profiles/matrix.yaml"
    matrix.write_text(edit(_MATRIX), "utf-8")
    return profiles.load_spec(matrix)


def test_a_planned_extension_is_never_offered() -> None:
    """Sem hardware a linha fica fora da matriz e dos extras."""
    rows = tuple(_marked(e) for e in TABLE.extensions)
    table = replace(TABLE, extensions=rows)
    offered = set(table.matrix_names()) | set(table.extra_names())
    check_equal(offered & set(_PLANNED), set[str]())


def test_zcmt_and_zce_are_delivered() -> None:
    """O Zcmt e o Zce têm hardware e entram na matriz."""
    for name in _PLANNED:
        check(not TABLE.get(name).planned, f"{name} is delivered")
        check(name in TABLE.matrix_names(), f"{name} is in the matrix")


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (["Zba", "Zbb", "Zbs"], ["B"]),
        (["B", "Zbb"], ["B"]),
        (["Zca", "Zcb"], ["Zcb"]),
        (["Zbc", "Zbkc"], ["Zbc"]),
        (["Zcb", "Zcmp", "Zcmt"], ["Zce"]),
        (["Zicsr", "Zicntr"], ["Zicntr"]),
        (["M", "Zmmul"], ["M", "Zmmul"]),
    ],
)
def test_the_canonical_names(given: list[str], expected: list[str]) -> None:
    """Grupos completos viram o grupo e o implícito sai."""
    check_equal(canonical(given), expected)


@pytest.mark.parametrize(
    ("extensions", "march"),
    [
        (["M", "Zba", "Zbb", "Zbs"], "rv32imb"),
        (["B", "Zicntr"], "rv32ib_zicsr_zicntr"),
        (["Zbc", "Zbkc"], "rv32i_zbc"),
        (["Zca", "Zcb", "Zcmp", "Zcmt"], "rv32i_zicsr_zce"),
        (["Zcmt"], "rv32i_zicsr_zcmt"),
    ],
)
def test_the_march_of_the_new_names(extensions: list[str], march: str) -> None:
    """A letra B e o Zce entram no `-march` no lugar dos membros."""
    core = {"xlen": 32, "base": "I", "extensions": extensions}
    check_equal(march_of(core), march)


def test_the_misa_has_c_b_and_u() -> None:
    """C vem do Zca, B dos três Zb e U do modo usuário."""
    text = misa_lines(TABLE)
    check_in("misa(MISA_BIT_C) := to_sl(ISA_ZCA);", text)
    check_in("misa(MISA_BIT_B) := to_sl(CAP_B);", text)
    check_in("misa(MISA_BIT_U) := to_sl(ISA_U);", text)


def test_a_profile_is_checked_by_rule(tmp_path: Path) -> None:
    """Um nome é conferido sem expandir a matriz completa."""
    spec = _spec(tmp_path, _all_delivered())
    name = "rv32imb_zicntr_zce"
    found = profiles.find(spec, name)
    if found is None:
        pytest.fail(f"{name} not found")
    check(found.generics["ISA_ZCE"] is True, "Zce is on")
    check(found.generics["ISA_ZCA"] is True, "Zca comes with Zce")
    check(found.generics["ISA_ZBA"] is True, "Zba comes with B")
    for refused in (
        "rv32i_zba_zbb_zbs",
        "rv32i_zcb_zcmp_zcmt",
        "rv32ib_zba",
        "rv32i_zca_zcb",
        "rv32i_zfoo",
    ):
        check(profiles.find(spec, refused) is None, refused)


def test_a_sample_is_valid_repeatable_and_has_each_alone(
    tmp_path: Path,
) -> None:
    """A amostra do CI traz cada extensão sozinha."""
    spec = _spec(tmp_path, _all_delivered())
    found = profiles.sample(spec, _SAMPLE)
    check_equal(len(found), _SAMPLE)
    check_equal(found, profiles.sample(spec, _SAMPLE))
    names = {p.name for p in found}
    for name in ("rv32i", "rv32ib", "rv32i_zce", "rv32i_zbkx"):
        check_in(name, names)
    for profile in found:
        check(profiles.find(spec, profile.name) == profile, profile.name)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({}, ""),
        ({"MUL_RADIX": "4"}, "MUL_RADIX 4 exige"),
        ({"MUL_RADIX": "4", "MUL_IMPL": "ASIC_ITER"}, ""),
        ({"MUL_STAGES": "3"}, "MUL_STAGES diferente"),
        ({"DIV_RADIX": "8"}, "DIV_RADIX accepts"),
        ({"PRIV_PMP_ENTRIES": "16"}, "exige ISA_ZICSR"),
        ({"PRIV_PMP_ENTRIES": "16", "ISA_ZICSR": "true"}, ""),
    ],
)
def test_the_parameter_rules(values: dict[str, str], message: str) -> None:
    """A conferência do Tools é a do `check_config`."""
    found = check_values(TABLE.parameters, TABLE.parameter_rules, values)
    check_equal(bool(found), bool(message))
    check_in(message, found)


def test_a_riscv_profile_may_ask_for_a_parameter() -> None:
    """Um perfil como o MC200-32 cabe só com uma linha na tabela."""
    profile = RiscvProfile(
        name="Test32",
        xlen=32,
        base="I",
        requires=("Zicsr",),
        parameters=(("PRIV_PMP_ENTRIES", ("16", "64")),),
    )
    table = replace(TABLE, riscv_profiles=(profile,))
    with pytest.raises(ValueError, match="PRIV_PMP_ENTRIES 16 or 64"):
        table.check_riscv_profile("Test32", 32, "I", {"Zicsr"})
    chosen = {"PRIV_PMP_ENTRIES": "16"}
    check_equal(
        table.check_riscv_profile("Test32", 32, "I", {"Zicsr"}, chosen),
        "Test32",
    )
    text = profile_asserts(table, constant_of, "RV64", "RVE")
    check_in("(PRIV_PMP_ENTRIES = 16 or PRIV_PMP_ENTRIES = 64)", text)


def test_the_combinations_that_pick_a_library_are_few(tmp_path: Path) -> None:
    """As escolhas de biblioteca dão seis perfis por base."""
    spec = _spec(tmp_path, _all_delivered())
    found = profiles.combinations(spec, LIBRARY_CHOICES)
    names = {p.name for p in found}
    # Uma base, M e Zmmul (excludentes) e B ligada ou não: 3 x 2.
    check_equal(len(found), 6)
    for name in ("rv32i", "rv32ib", "rv32im", "rv32imb", "rv32i_zmmul"):
        check_in(name, names)
    check_equal(
        {multilib_of(_core(p)) for p in found if p.base == "rv32i"},
        {
            ".",
            "rv32i_zmmul/ilp32",
            "rv32im_zmmul/ilp32",
            "rv32i_zba_zbb_zbs/ilp32",
            "rv32i_zmmul_zba_zbb_zbs/ilp32",
            "rv32im_zmmul_zba_zbb_zbs/ilp32",
        },
    )


def _core(profile: profiles.Profile) -> dict[str, object]:
    """Monta o bloco `core` de um perfil da matriz."""
    return legacy_to_core(profile.name, [])


def test_the_requests_of_a_matrix_are_a_bounded_sample(
    tmp_path: Path,
) -> None:
    """O `-march` de uma matriz confere uma amostra, não todos."""
    spec = _spec(tmp_path, _all_delivered())
    check(
        len(profiles.expand(spec)) > _SAMPLE_BOUND,
        "the matrix is larger than the sample",
    )
    found = of_spec(tmp_path / "profiles/matrix.yaml", "matrix")
    check(len(found) <= _SAMPLE_BOUND, f"{len(found)} requests")
    marches = {request.march for request in found}
    for march in ("rv32imb", "rv32ib", "rv32i_zbc", "rv32i_zbkx"):
        check_in(march, marches)
