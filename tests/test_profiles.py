"""Tests for profiles."""

import argparse
import json
from pathlib import Path

import pytest
from support import (
    check,
    check_equal,
    check_false,
    check_in,
    check_is,
    check_not_in,
)

from riscv_tools import cli
from riscv_tools.profiles import expand, load_spec

CORE_SPEC = """
base: rv32i
extensions:
  - {name: Zicclsm,  config_key: ISA_ZICCLSM}
  - {name: Zicsr,    config_key: ISA_ZICSR}
  - {name: Zicntr,   config_key: ISA_ZICNTR, implies: [ISA_ZICSR]}
  - {name: Zifencei, config_key: ISA_ZIFENCEI}
  - {name: Zmmul,    config_key: ISA_ZMMUL}
  - {name: M,        config_key: ISA_M, base_letter: m}
mutually_exclusive:
  - [M, Zmmul]
  - [Zicsr, Zicntr]
"""

# The thirty-six names of the profile table of the extra plan.
PROFILE_NAMES = [
    "rv32i",
    "rv32i_zifencei",
    "rv32i_zicsr",
    "rv32i_zicsr_zifencei",
    "rv32i_zicntr",
    "rv32i_zicntr_zifencei",
    "rv32i_zicclsm",
    "rv32i_zicclsm_zifencei",
    "rv32i_zicclsm_zicsr",
    "rv32i_zicclsm_zicsr_zifencei",
    "rv32i_zicclsm_zicntr",
    "rv32i_zicclsm_zicntr_zifencei",
    "rv32i_zmmul",
    "rv32i_zifencei_zmmul",
    "rv32i_zicsr_zmmul",
    "rv32i_zicsr_zifencei_zmmul",
    "rv32i_zicntr_zmmul",
    "rv32i_zicntr_zifencei_zmmul",
    "rv32i_zicclsm_zmmul",
    "rv32i_zicclsm_zifencei_zmmul",
    "rv32i_zicclsm_zicsr_zmmul",
    "rv32i_zicclsm_zicsr_zifencei_zmmul",
    "rv32i_zicclsm_zicntr_zmmul",
    "rv32i_zicclsm_zicntr_zifencei_zmmul",
    "rv32im",
    "rv32im_zifencei",
    "rv32im_zicsr",
    "rv32im_zicsr_zifencei",
    "rv32im_zicntr",
    "rv32im_zicntr_zifencei",
    "rv32im_zicclsm",
    "rv32im_zicclsm_zifencei",
    "rv32im_zicclsm_zicsr",
    "rv32im_zicclsm_zicsr_zifencei",
    "rv32im_zicclsm_zicntr",
    "rv32im_zicclsm_zicntr_zifencei",
]


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "spec.yaml"
    path.write_text(text)
    return path


def test_core_spec_has_thirty_six_profiles(tmp_path: Path) -> None:
    """Zicclsm x2, CSRs x3, Zifencei x2 and multiplier x3."""
    profiles = expand(load_spec(_write(tmp_path, CORE_SPEC)))
    check_equal(len(profiles), 36)
    check_equal(len({p.name for p in profiles}), 36)


def test_the_names_are_exactly_the_table_of_the_plan(tmp_path: Path) -> None:
    """The names are exactly the table of the plan."""
    names = {p.name for p in expand(load_spec(_write(tmp_path, CORE_SPEC)))}
    check_equal(names, set(PROFILE_NAMES))


def test_no_profile_breaks_a_rule(tmp_path: Path) -> None:
    """No profile breaks a rule."""
    for p in expand(load_spec(_write(tmp_path, CORE_SPEC))):
        check_false({"M", "Zmmul"} <= set(p.extensions))
        check_false({"Zicsr", "Zicntr"} <= set(p.extensions))


def test_a_name_never_cites_zicsr_next_to_zicntr(tmp_path: Path) -> None:
    """A name never cites zicsr next to zicntr."""
    for p in expand(load_spec(_write(tmp_path, CORE_SPEC))):
        if "Zicntr" in p.extensions:
            check_not_in("zicsr", p.name)


def test_zicntr_turns_zicsr_on(tmp_path: Path) -> None:
    """Zicntr turns zicsr on."""
    by_name = {
        p.name: p for p in expand(load_spec(_write(tmp_path, CORE_SPEC)))
    }
    p = by_name["rv32im_zicclsm_zicntr_zifencei"]
    check_is(p.generics["ISA_ZICNTR"], True)
    check_is(p.generics["ISA_ZICSR"], True)
    check_is(p.generics["ISA_M"], True)
    check_is(p.generics["ISA_ZMMUL"], False)
    q = by_name["rv32i_zicsr"]
    check(
        q.generics["ISA_ZICNTR"] is False and q.generics["ISA_ZICSR"] is True
    )


def test_the_core_without_csrs_and_without_zicclsm_is_valid(
    tmp_path: Path,
) -> None:
    """The core without csrs and without zicclsm is valid."""
    by_name = {
        p.name: p for p in expand(load_spec(_write(tmp_path, CORE_SPEC)))
    }
    p = by_name["rv32i"]
    check_is(p.generics["ISA_ZICSR"], False)
    check_is(p.generics["ISA_ZICCLSM"], False)


def test_the_order_of_the_specification_orders_the_profiles(
    tmp_path: Path,
) -> None:
    """The order of the specification orders the profiles."""
    profiles = expand(load_spec(_write(tmp_path, CORE_SPEC)))
    check_equal(
        [len(p.extensions) for p in profiles],
        sorted(len(p.extensions) for p in profiles),
    )


def test_an_absent_token_still_marks_a_missing_extension(
    tmp_path: Path,
) -> None:
    """An absent token still marks a missing extension."""
    text = CORE_SPEC.replace(
        "{name: Zicclsm,  config_key: ISA_ZICCLSM}",
        "{name: Zicclsm,  config_key: ISA_ZICCLSM, absent_token: nozicclsm}",
    )
    names = {p.name for p in expand(load_spec(_write(tmp_path, text)))}
    check_in("rv32i_nozicclsm", names)
    check_in("rv32i", names, "the plain name is the one with Zicclsm")


def test_a_rule_naming_an_unknown_extension_fails(tmp_path: Path) -> None:
    """A rule naming an unknown extension fails."""
    text = CORE_SPEC.replace("[M, Zmmul]", "[M, Zbb]")
    with pytest.raises(ValueError, match="Zbb"):
        load_spec(_write(tmp_path, text))


def test_a_repeated_extension_fails(tmp_path: Path) -> None:
    """A repeated extension fails."""
    text = CORE_SPEC.replace(
        "  - {name: Zifencei, config_key: ISA_ZIFENCEI}\n",
        "  - {name: Zicsr, config_key: ISA_ZICSR}\n",
    )
    with pytest.raises(ValueError, match="repeated"):
        load_spec(_write(tmp_path, text))


def test_a_spec_without_extensions_fails(tmp_path: Path) -> None:
    """A spec without extensions fails."""
    with pytest.raises(ValueError, match="extensions"):
        load_spec(_write(tmp_path, "base: rv32i\n"))


def test_cli_prints_ghdl_generics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Cli prints ghdl generics."""
    spec = _write(tmp_path, CORE_SPEC)
    args = argparse.Namespace(spec=str(spec), format="generics", sample=None)
    cli.cmd_profiles(args)
    lines = capsys.readouterr().out.splitlines()
    check_equal(len(lines), 36)
    expected = (
        "rv32im_zicclsm_zicntr -gISA_ZICCLSM=true -gISA_ZICSR=true"
        " -gISA_ZICNTR=true"
        " -gISA_ZIFENCEI=false -gISA_ZMMUL=false -gISA_M=true"
    )
    check_in(expected, lines)


def test_the_command_needs_no_config(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The command needs no config."""
    spec = _write(tmp_path, CORE_SPEC)
    monkeypatch.setattr(
        "sys.argv", ["riscv-tools", "profiles", "--spec", str(spec)]
    )
    cli.main()
    check_equal(len(capsys.readouterr().out.splitlines()), 36)


# The matrix of the core with the event counters: Zihpm joins Zicntr and
# each implies Zicsr.
HPM_SPEC = CORE_SPEC.replace(
    "  - {name: Zifencei,",
    "  - {name: Zihpm,    config_key: ISA_ZIHPM,  implies: [ISA_ZICSR]}\n"
    "  - {name: Zifencei,",
).replace("  - [Zicsr, Zicntr]\n", "  - [Zicsr, Zicntr]\n  - [Zicsr, Zihpm]\n")


def test_the_matrix_with_zihpm_has_sixty_profiles(tmp_path: Path) -> None:
    """Five states of CSR block give sixty profiles."""
    profiles = expand(load_spec(_write(tmp_path, HPM_SPEC)))
    check_equal(len(profiles), 60)
    check_equal(len({p.name for p in profiles}), 60)


def test_zihpm_turns_zicsr_on_and_never_cites_it(tmp_path: Path) -> None:
    """A profile with Zihpm has Zicsr on and no zicsr in its name."""
    for p in expand(load_spec(_write(tmp_path, HPM_SPEC))):
        if "Zihpm" in p.extensions:
            check_is(p.generics["ISA_ZICSR"], True)
            check_not_in("zicsr", p.name)


def test_zicntr_and_zihpm_come_together_in_the_spec_order(
    tmp_path: Path,
) -> None:
    """Zicntr and Zihpm together are named zicntr_zihpm."""
    names = {p.name for p in expand(load_spec(_write(tmp_path, HPM_SPEC)))}
    check_in("rv32im_zicclsm_zicntr_zihpm_zifencei", names)
    check_in("rv32i_zihpm_zifencei_zmmul", names)
    check_false(any("zihpm_zicntr" in n for n in names))


# The same matrix with the two bases of the core: 32 registers (RV32I)
# and 16 registers (RV32E).
TWO_BASES_SPEC = HPM_SPEC.replace(
    "base: rv32i\n",
    "bases:\n"
    "  - {name: rv32i, config: {num_regs: 32}}\n"
    "  - {name: rv32e, config: {num_regs: 16}}\n",
)


def test_two_bases_give_a_hundred_and_twenty_profiles(
    tmp_path: Path,
) -> None:
    """Each base takes the sixty combinations."""
    profiles = expand(load_spec(_write(tmp_path, TWO_BASES_SPEC)))
    check_equal(len(profiles), 120)
    check_equal(len({p.name for p in profiles}), 120)
    check_equal(sum(p.base == "rv32e" for p in profiles), 60)


def test_the_rv32e_names_follow_the_rv32i_names(tmp_path: Path) -> None:
    """Only the base name changes from rv32i to rv32e."""
    profiles = expand(load_spec(_write(tmp_path, TWO_BASES_SPEC)))
    by_base = {
        b: {p.name for p in profiles if p.base == b}
        for b in ("rv32i", "rv32e")
    }
    check_equal(
        {n.replace("rv32e", "rv32i", 1) for n in by_base["rv32e"]},
        by_base["rv32i"],
    )
    check_in("rv32em_zicclsm_zicntr_zihpm_zifencei", by_base["rv32e"])
    check_in("rv32e", by_base["rv32e"])


def test_the_base_sets_num_regs(tmp_path: Path) -> None:
    """The generic of the base comes first in the profile."""
    by_name = {
        p.name: p for p in expand(load_spec(_write(tmp_path, TWO_BASES_SPEC)))
    }
    check_equal(by_name["rv32im"].generics["num_regs"], 32)
    check_equal(by_name["rv32em"].generics["num_regs"], 16)
    check_equal(next(iter(by_name["rv32e"].generics)), "num_regs")


def test_the_profiles_come_base_by_base(tmp_path: Path) -> None:
    """Every rv32i profile comes before the first rv32e profile."""
    bases = [
        p.base for p in expand(load_spec(_write(tmp_path, TWO_BASES_SPEC)))
    ]
    check_equal(bases, ["rv32i"] * 60 + ["rv32e"] * 60)


def test_cli_prints_the_register_count_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The generics format carries -gnum_regs with the number."""
    spec = _write(tmp_path, TWO_BASES_SPEC)
    cli.cmd_profiles(
        argparse.Namespace(spec=str(spec), format="generics", sample=None)
    )
    lines = capsys.readouterr().out.splitlines()
    check_equal(len(lines), 120)
    check_in("rv32e -gnum_regs=16 -gISA_ZICCLSM=false", lines[60])


def test_base_and_bases_together_fail(tmp_path: Path) -> None:
    """A specification gives `base` or `bases`, not both."""
    text = TWO_BASES_SPEC + "base: rv32i\n"
    with pytest.raises(ValueError, match="base"):
        load_spec(_write(tmp_path, text))


def test_a_repeated_base_fails(tmp_path: Path) -> None:
    """A repeated base name fails."""
    text = TWO_BASES_SPEC.replace("rv32e", "rv32i")
    with pytest.raises(ValueError, match="repeated"):
        load_spec(_write(tmp_path, text))


def test_a_spec_without_a_base_fails(tmp_path: Path) -> None:
    """A specification without base fails."""
    text = CORE_SPEC.replace("base: rv32i\n", "")
    with pytest.raises(ValueError, match="base"):
        load_spec(_write(tmp_path, text))


# The two bases as generics of the core (the base list format) and as
# the extensions I and E over a base with no letter (the letter format).
HAS_E_BASES_SPEC = HPM_SPEC.replace(
    "base: rv32i\n",
    "bases:\n"
    "  - {name: rv32i, config: {RVE: false}}\n"
    "  - {name: rv32e, config: {RVE: true}}\n",
)
LETTER_SPEC = (
    HPM_SPEC.replace("base: rv32i\n", "base: rv32\n").replace(
        "extensions:\n",
        "extensions:\n"
        "  - {name: I,        base_letter: i}\n"
        "  - {name: E,        config_key: RVE, base_letter: e}\n",
    )
    + "  - [I, E]\nrequires_any:\n  - [I, E]\n"
)


def _generics_of(tmp_path: Path, text: str) -> dict[str, dict[str, object]]:
    return {
        p.name: dict(p.generics)
        for p in expand(load_spec(_write(tmp_path, text)))
    }


def _printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fmt: str, text: str
) -> str:
    spec = _write(tmp_path, text)
    cli.cmd_profiles(
        argparse.Namespace(spec=str(spec), format=fmt, sample=None)
    )
    return capsys.readouterr().out


def test_the_letter_format_gives_the_names_of_the_bases_format(
    tmp_path: Path,
) -> None:
    """Both formats give the same 120 names and generics."""
    old = _generics_of(tmp_path, HAS_E_BASES_SPEC)
    new = _generics_of(tmp_path, LETTER_SPEC)
    check_equal(len(new), 120)
    check_equal(new, old)
    check_in("rv32e", new)
    check_in("rv32em_zicclsm_zicntr_zihpm_zifencei", new)
    check_in("rv32i_zmmul", new)


def test_the_letter_format_prints_the_same_generics_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The generics format prints the same flags in the same order."""
    lines = [
        sorted(_printed(tmp_path, capsys, "generics", t).splitlines())
        for t in (HAS_E_BASES_SPEC, LETTER_SPEC)
    ]
    check_equal(lines[0], lines[1])
    check(
        any(
            line.startswith("rv32e -gRVE=true -gISA_ZICCLSM=false ")
            for line in lines[1]
        )
    )


def test_the_letter_format_prints_the_same_json_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The json format lists the same names and generics."""
    seen = [
        {
            p["name"]: p["generics"]
            for p in json.loads(_printed(tmp_path, capsys, "json", t))
        }
        for t in (HAS_E_BASES_SPEC, LETTER_SPEC)
    ]
    check_equal(seen[0], seen[1])


def test_every_letter_profile_has_exactly_one_of_i_and_e(
    tmp_path: Path,
) -> None:
    """Each profile has exactly one of I and E."""
    for p in expand(load_spec(_write(tmp_path, LETTER_SPEC))):
        check_equal(len({"I", "E"} & set(p.extensions)), 1)
        check_equal(p.generics["RVE"], "E" in p.extensions)


def test_without_the_requirement_a_profile_may_lack_both_letters(
    tmp_path: Path,
) -> None:
    """Without `requires_any` a profile may have neither letter."""
    text = LETTER_SPEC.replace("requires_any:\n  - [I, E]\n", "")
    names = {p.name for p in expand(load_spec(_write(tmp_path, text)))}
    check_in("rv32", names)
    check_equal(len(names), 180)


def test_without_the_exclusion_a_profile_may_have_both_letters(
    tmp_path: Path,
) -> None:
    """Without the exclusion the name carries both letters."""
    text = LETTER_SPEC.replace("  - [I, E]\nrequires_any", "requires_any")
    names = {p.name for p in expand(load_spec(_write(tmp_path, text)))}
    check_in("rv32ie", names)


def test_an_extension_with_a_letter_may_omit_the_generic(
    tmp_path: Path,
) -> None:
    """Extension I carries no generic."""
    profiles = expand(load_spec(_write(tmp_path, LETTER_SPEC)))
    check_equal(len(profiles[0].generics), 8)
    check_not_in("I", profiles[0].generics)


def test_an_extension_without_config_key_or_letter_fails(
    tmp_path: Path,
) -> None:
    """An extension needs a config_key or a base letter."""
    text = LETTER_SPEC.replace("{name: I,        base_letter: i}", "{name: I}")
    with pytest.raises(ValueError, match="config_key"):
        load_spec(_write(tmp_path, text))


def test_the_old_generic_key_of_an_extension_is_refused(
    tmp_path: Path,
) -> None:
    """Só o formato novo vale: `generic` dá erro."""
    text = LETTER_SPEC.replace("config_key: ISA_ZICSR", "generic: isa_zicsr")
    with pytest.raises(ValueError, match="uses `config_key`, not `generic`"):
        load_spec(_write(tmp_path, text))


def test_the_old_generics_key_of_a_base_is_refused(tmp_path: Path) -> None:
    """Só o formato novo vale: `generics` numa base dá erro."""
    text = (
        "bases:\n  - {name: rv32i, generics: {rve: false}}\n"
        "extensions:\n  - {name: I, base_letter: i}\n"
    )
    with pytest.raises(ValueError, match="`config`, not `generics`"):
        load_spec(_write(tmp_path, text))


def test_the_generics_output_carries_the_config_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A saída `generics` traz RVE e ISA_X, a base primeiro."""
    text = (
        "bases:\n  - {name: rv32e, config: {RVE: true}}\n"
        "extensions:\n  - {name: M, config_key: ISA_M, base_letter: m,"
        " implies: [ISA_ZMMUL]}\n  - {name: Zmmul, config_key: ISA_ZMMUL}\n"
        "mutually_exclusive:\n  - [M, Zmmul]\n"
    )
    spec = _write(tmp_path, text)
    cli.cmd_profiles(
        argparse.Namespace(spec=str(spec), format="generics", sample=None)
    )
    lines = capsys.readouterr().out.splitlines()
    check_in("rv32em -gRVE=true -gISA_M=true -gISA_ZMMUL=true", lines)
