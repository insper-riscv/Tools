"""fit_estimate: política, tabela, estimador e V11 a V14, V18."""

import argparse
import inspect
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml

from riscv_tools import fit_estimate as fe
from riscv_tools import quartus_reports as qr
from riscv_tools.cli.calibrate_cmd import cmd_check_fit
from riscv_tools.fit_estimate.policy import blocks_finding, logic_finding
from riscv_tools.memory_map.storage import INSTR, LutMemory

RESOURCES: dict[str, Any] = {
    "logic": {"unit": "le", "total": 22320},
    "block_ram": {"kind": "m9k", "blocks": 66, "bits_per_block": 9216},
    "multipliers": {"kind": "dsp9x9", "total": 132},
    "plls": 4,
    "user_pins": 153,
}
CAPACITY = fe.capacity_from_resources(RESOURCES)


def fictional_table(
    max_pct: float | None = 4.0, core: float = 6000.0
) -> fe.CalibrationTable:
    """Monta uma tabela de coeficientes inventados em LEs."""
    coefficients: dict[str, float | None] = {
        "core.rv32i": core,
        "extensions.Zicsr": 300.0,
        "extensions.Zmmul": 500.0,
        "extensions.M": 900.0,
        "zihpm.a0": 100.0,
        "zihpm.a1": 20.0,
        "zihpm.a2": 1.0,
        "cache.icache.c0": 0.0,
        "cache.icache.c1": 2.0,
        "cache.dcache.c0": 0.0,
        "cache.dcache.c1": 3.0,
    }
    return fe.CalibrationTable(
        "fictional",
        "le",
        coefficients,
        error={"max_pct": max_pct, "map_to_fit_ratio": None},
    )


@pytest.mark.parametrize(
    "used, expected",
    [
        (85, fe.Level.PASS),
        (86, fe.Level.WARN),
        (100, fe.Level.WARN),
        (101, fe.Level.ERROR),
    ],
)
def test_the_policy_thresholds(used: int, expected: fe.Level) -> None:
    """Até 85 % passa, até 100 % avisa e acima é erro."""
    assert fe.classify(used, 100) == expected


def test_the_policy_has_no_option_to_force() -> None:
    """A política e o estimador não aceitam opção de forçar."""
    for func in (fe.classify, fe.estimate, fe.report_findings):
        names = inspect.signature(func).parameters
        assert not any("force" in name for name in names), func.__name__


def test_capacity_needs_every_resource() -> None:
    """A capacidade exige todos os recursos."""
    with pytest.raises(ValueError, match="incomplete"):
        fe.capacity_from_resources({"logic": {"unit": "le"}})
    assert CAPACITY.ram_bits == 66 * 9216


def test_the_terms_apply_the_isa_implications() -> None:
    """Zicntr implica Zicsr, M implica Zmmul; Sscofpmf só não conta."""
    spec = fe.ProfileSpec(
        isa=fe.IsaSpec(
            extensions=frozenset({"M", "Zicntr"}),
            extras=frozenset({"Sscofpmf"}),
        )
    )
    values = fe.terms(spec)
    assert "extensions.Zicsr" in values
    assert "extensions.Zmmul" in values
    assert "extensions.M" in values
    assert "extras.Sscofpmf" not in values


def test_the_estimate_adds_the_terms_of_the_table() -> None:
    """A estimativa soma os termos da tabela."""
    spec = fe.ProfileSpec(
        isa=fe.IsaSpec(extensions=frozenset({"M", "Zihpm"})),
        hpm=fe.HpmSpec(counters=4, width=40),
        caches=fe.CacheSpec(icache_kbit=32, dcache_kbit=32),
    )
    total, missing = fe.estimate_logic(spec, fictional_table(), 9216)
    expected = 6000 + 300 + 500 + 900 + (100 + 80 + 160) + 64 + 96
    assert total == expected
    assert not missing


def test_a_null_coefficient_is_reported_as_missing() -> None:
    """Um coeficiente nulo é relatado como ausente."""
    table = fictional_table()
    table.coefficients["extensions.Zicsr"] = None
    spec = fe.ProfileSpec(isa=fe.IsaSpec(extensions=frozenset({"Zicsr"})))
    _, missing = fe.estimate_logic(spec, table, 9216)
    assert missing == ("extensions.Zicsr",)


def test_blocks_follow_the_formula() -> None:
    """Blocos são os tetos das memórias mais caches e registradores."""
    spec = fe.ProfileSpec(
        caches=fe.CacheSpec(icache_kbit=32),
        memories=fe.MemorySpec(emulated_bytes=(4096, 1000), register_blocks=2),
    )
    # 32768 bits = 4 blocos de 9216 (3,55), 8000 = 1, 32768 = 4, + 2
    assert fe.blocks_needed(spec, 9216) == 4 + 1 + 4 + 2


def test_logic_above_capacity_is_v12_and_fails() -> None:
    """Lógica estimada acima da capacidade é V12, um erro."""
    spec = fe.ProfileSpec(isa=fe.IsaSpec(extensions=frozenset({"M"})))
    table = fictional_table(core=25100.0)
    result = fe.estimate(spec, table, CAPACITY, "de0-nano")
    assert not result.ok
    message = result.findings[-1].message
    assert message.startswith("E estimated logic "), message
    assert "exceeds 22,320 LE on 'de0-nano'" in message
    assert "expected error 4%" in message


def test_logic_between_85_and_100_percent_is_v13() -> None:
    """Lógica estimada entre 85 % e 100 % é um aviso V13."""
    spec = fe.ProfileSpec()
    table = fictional_table(core=20400.0)
    result = fe.estimate(spec, table, CAPACITY, "de0-nano")
    assert result.ok
    codes = [item.code for item in result.findings]
    assert codes == ["V13"]
    assert "only the fit decides" in result.findings[0].message


def test_emulated_memory_over_the_blocks_is_v11() -> None:
    """Memória emulada acima dos blocos do dispositivo é V11."""
    spec = fe.ProfileSpec(memories=fe.MemorySpec(emulated_bytes=(75 * 1152,)))
    result = fe.estimate(spec, fictional_table(), CAPACITY, "de0-nano")
    first = result.findings[0]
    assert first.code == "V11"
    assert first.message == (
        "E emulated memory needs 75 blocks above the 66 available on "
        "'de0-nano' (utilization 1.14)"
    )


def test_an_empty_table_only_emits_v18() -> None:
    """Com a tabela vazia, o estimador só emite V18."""
    table = fe.empty_table("max-10", "le")
    result = fe.estimate(fe.ProfileSpec(), table, CAPACITY, "de10-lite")
    assert [item.code for item in result.findings] == ["V18"]
    assert result.findings[0].message == (
        "W family 'max-10' has no calibration; capacity estimate skipped, "
        "only the fit decides"
    )
    assert result.ok and result.logic is None


def test_an_unvalidated_family_does_not_fail_on_logic() -> None:
    """Família com erro acima de 10 % só avisa, mesmo sem caber."""
    spec = fe.ProfileSpec()
    table = fictional_table(12.0, core=25000.0)
    result = fe.estimate(spec, table, CAPACITY, "x")
    assert result.ok
    assert "V18" in [item.code for item in result.findings]


def test_the_ratio_converts_the_estimate_to_the_fit() -> None:
    """A razão fit / síntese escala a estimativa."""
    table = fictional_table()
    table.error["map_to_fit_ratio"] = 0.5
    result = fe.estimate(fe.ProfileSpec(), table, CAPACITY, "x")
    assert result.logic == 3000.0


def test_the_report_lists_every_exceeded_resource_at_once() -> None:
    """O relatório lista de uma vez todo recurso estourado."""
    usage = qr.parse_summary(
        "Fitter Status : Successful - x\n"
        "Total logic elements : 22,901 / 22,320 ( 103 % )\n"
        "Total pins : 120 / 153 ( 78 % )\n"
        "Total memory bits : 612,000 / 608,256 ( 101 % )\n"
        "Embedded Multiplier 9-bit elements : 140 / 132 ( 106 % )\n"
        "Total PLLs : 2 / 4 ( 50 % )\n"
    )
    findings = fe.report_findings(usage, CAPACITY)
    errors = [item for item in findings if item.severity == "E"]
    assert len(errors) == 1
    assert errors[0].message == (
        "E fit report exceeds: logic LE 22,901/22,320; "
        "RAM bits 612,000/608,256; multipliers 140/132"
    )


def test_a_report_inside_the_capacity_passes_with_a_slack_warning() -> None:
    """Um relatório entre 85 % e 100 % só avisa."""
    usage = qr.parse_summary(
        "Fitter Status : Successful - x\n"
        "Total logic elements : 20,400 / 22,320 ( 91 % )\n"
    )
    findings = fe.report_findings(usage)
    assert [item.severity for item in findings] == ["W"]


def test_the_table_is_read_from_a_file_and_the_vocabulary_is_enforced(
    tmp_path: Path,
) -> None:
    """A tabela é um arquivo e chave fora dos catálogos é recusada."""
    path = tmp_path / "t.yaml"
    data: dict[str, Any] = {
        "family": "cyclone-v",
        "unit": "alm",
        "coefficients": {"extensions": {"Zicsr": 12, "M": None}},
        "error": {"max_pct": 3},
    }
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    table = fe.load_table(path, fe.DEFAULT_VOCABULARY)
    assert table.coefficients["extensions.Zicsr"] == 12.0
    assert table.logic_error_enabled
    data["coefficients"]["extensions"]["Zbb"] = 1
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="not in the catalogs"):
        fe.load_table(path, fe.DEFAULT_VOCABULARY)
    data["unit"] = "lut"
    with pytest.raises(ValueError, match="unit"):
        fe.table_from_mapping(data)


def test_flatten_and_nest_are_inverse() -> None:
    """Flatten e nest são inversos."""
    nested = {"core": {"rv32i": 1.0}, "cache": {"icache": {"c1": 2.0}}}
    assert fe.nest(fe.flatten(nested)) == nested


def test_check_fit_command_fails_on_an_exceeded_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """O `check-fit` sai com 1 e lista os recursos estourados."""
    (tmp_path / "x.fit.summary").write_text(
        "Fitter Status : Successful - x\n"
        "Total logic elements : 22,901 / 22,320 ( 103 % )\n",
        encoding="utf-8",
    )
    board = tmp_path / "board.yaml"
    board.write_text(yaml.safe_dump({"resources": RESOURCES}))
    args = argparse.Namespace(
        reports=".", board="board.yaml", root=str(tmp_path), config=None
    )
    with pytest.raises(SystemExit) as raised:
        cmd_check_fit(args)
    assert raised.value.code == 1
    assert (
        "fit report exceeds: logic LE 22,901/22,320" in capsys.readouterr().err
    )


def test_a_device_without_blocks_is_reported() -> None:
    """Capacidade zero estoura, sem divisão por zero."""
    empty = replace(CAPACITY, ram_blocks=0, logic=0)
    assert (blocks_finding(1, empty, "x") is not None) is True
    assert (logic_finding(1, empty, "x", None) is not None) is True


def test_v18_admits_the_memories_it_still_checks() -> None:
    """A V18 não pode dizer que pulou a estimativa junto de um V12."""
    spec = fe.ProfileSpec(
        memories=fe.MemorySpec(lut_memories=(LutMemory(INSTR, 1 << 20),))
    )
    table = fe.empty_table("max-10", "le")
    result = fe.estimate(spec, table, CAPACITY, "x")
    messages = {item.code: item.message for item in result.findings}
    assert "V12" in messages
    assert "memories kept in logic are checked" in messages["V18"]
