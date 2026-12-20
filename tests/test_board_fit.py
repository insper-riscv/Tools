"""Testes da regra de fit (V11 a V13) e do seu relatório."""

from pathlib import Path
from typing import Any

import pytest
from catalog_support import (
    fresh_board,
    fresh_platform,
    write,
    write_catalog,
)
from support import check, check_equal

from riscv_tools.board_check import Finding, check_platform, fit_report
from riscv_tools.board_schema import Catalog

TABLE: dict[str, Any] = {
    "family": "fam",
    "unit": "le",
    "coefficients": {
        "core": {"rv32i": 400.0, "rv32e": 380.0},
        "extensions": {"Zicsr": 50.0},
        "cache": {
            "icache": {"c0": 0.0, "c1": 2.0},
            "dcache": {"c0": 0.0, "c1": 4.0},
        },
        "backends": {"sdram_16": 0.0},
        "per_block_glue": 1.0,
    },
    "error": {"rms_pct": 1.0, "max_pct": 2.0, "map_to_fit_ratio": 1.0},
}


def _fit_platform() -> dict[str, Any]:
    """Monta uma plataforma cujo perfil e caches a tabela precifica."""
    platform = fresh_platform()
    platform["profile"] = "rv32i_zicsr"
    platform["regions"][1]["size"] = "28K"
    platform["instr_banks"]["banks"] = [
        {"name": "A", "base": "0x1000", "size": "12K"},
        {"name": "B", "base": "0x4000", "size": "16K"},
    ]
    platform["memory"]["icache"] = {"enabled": True, "size_bits": 8192}
    platform["memory"]["dcache"] = {"enabled": True, "size_bits": 8192}
    return platform


def _board(logic: int = 1000, blocks: int = 100) -> dict[str, Any]:
    """Monta a placa com as capacidades que um teste pede."""
    board = fresh_board()
    board["resources"]["logic"]["total"] = logic
    board["resources"]["block_ram"]["blocks"] = blocks
    return board


def _run(
    root: Path,
    platform: dict[str, Any],
    board: dict[str, Any],
    table: dict[str, Any] | None = None,
) -> list[Finding]:
    """Monta o catálogo e a tabela e depois verifica a plataforma."""
    write_catalog(root, board)
    write(root / "boards" / "calibration" / "fam.yaml", table or TABLE)
    return check_platform(platform, root)


def _texts(findings: list[Finding]) -> list[str]:
    """Formata os achados como as mensagens redigidas no plano."""
    return [str(finding) for finding in findings]


def test_a_reduced_profile_that_fits_gives_no_message(tmp_path: Path) -> None:
    """531 LEs e 35 blocos estão longe da capacidade."""
    check_equal(_run(tmp_path, _fit_platform(), _board()), [])


def test_blocks_above_the_capacity_are_an_error(tmp_path: Path) -> None:
    """As memórias e as caches pedem mais do que o dispositivo tem."""
    found = _texts(_run(tmp_path, _fit_platform(), _board(blocks=30)))
    check_equal(
        found,
        [
            "E emulated memory needs 35 blocks above the 30 available on"
            " 'bd' (utilization 1.17)"
        ],
    )


def test_blocks_between_85_and_100_percent_warn(tmp_path: Path) -> None:
    """Perto da capacidade, só o fit decide."""
    found = _texts(_run(tmp_path, _fit_platform(), _board(blocks=40)))
    check_equal(
        found,
        [
            "W emulated memory needs 35 blocks, 88% of the 40 available on"
            " 'bd'; only the fit decides"
        ],
    )


def test_logic_above_the_capacity_is_an_error(tmp_path: Path) -> None:
    """Os termos são 450 + 2 * 8 + 4 * 8 + 33 blocos = 531 LEs."""
    found = _texts(_run(tmp_path, _fit_platform(), _board(logic=400)))
    check_equal(len(found), 1)
    check(found[0].startswith("E estimated logic 531 LE exceeds 400 LE"))


def test_logic_near_the_capacity_warns(tmp_path: Path) -> None:
    """531 LEs de 620 são 86 %."""
    found = _texts(_run(tmp_path, _fit_platform(), _board(logic=620)))
    check_equal(len(found), 1)
    check(found[0].startswith("W estimated logic 531 LE is 86%"))


def test_a_platform_without_profile_is_not_estimated(tmp_path: Path) -> None:
    """Plataformas anteriores ao campo profile seguem passando."""
    platform = _fit_platform()
    del platform["profile"]
    check_equal(_run(tmp_path, platform, _board(logic=1, blocks=1)), [])


def test_an_invalid_table_is_a_v1_error(tmp_path: Path) -> None:
    """Uma tabela sem a unidade é recusada, não ignorada."""
    found = _run(tmp_path, _fit_platform(), _board(), {"family": "fam"})
    check_equal([item.rule for item in found], ["V1"])
    check("calibration of family 'fam'" in found[0].text)


@pytest.mark.parametrize("blocks", [100, 30])
def test_the_capacity_report(tmp_path: Path, blocks: int) -> None:
    """O relatório traz os números de cada recurso e os achados."""
    write_catalog(tmp_path, _board(blocks=blocks))
    write(tmp_path / "boards" / "calibration" / "fam.yaml", TABLE)
    report, found = fit_report(
        _fit_platform(), "bd", Catalog.for_root(tmp_path)
    )
    if report is None:
        raise AssertionError("no report")
    check_equal(report["ram_blocks"]["estimated"], 35)
    check_equal(report["ram_blocks"]["total"], blocks)
    check_equal(
        report["logic"],
        {"estimated": 531, "total": 1000, "utilization": 0.531},
    )
    check_equal(len(report["findings"]), len(found))


@pytest.mark.parametrize(
    ("logic", "blocks", "resource"),
    [(0, 100, "logic"), (1000, 0, "ram_blocks")],
)
def test_a_zero_capacity_has_no_utilization(
    tmp_path: Path, logic: int, blocks: int, resource: str
) -> None:
    """Uma capacidade zero é um achado de erro, não uma divisão."""
    write_catalog(tmp_path, _board(logic=logic, blocks=blocks))
    write(tmp_path / "boards" / "calibration" / "fam.yaml", TABLE)
    report, found = fit_report(
        _fit_platform(), "bd", Catalog.for_root(tmp_path)
    )
    if report is None:
        raise AssertionError("no report")
    check_equal(report[resource]["utilization"], None)
    check_equal([item.level for item in found], ["E"])


@pytest.mark.parametrize("base", ["rv64i", "rv64e"])
def test_a_rv64_profile_is_a_lower_bound(tmp_path: Path, base: str) -> None:
    """A tabela não tem núcleo RV64, então a V18 o cita e nada falha."""
    platform = _fit_platform()
    platform["profile"] = f"{base}_zicsr"
    found = _run(tmp_path, platform, _board())
    check_equal([(item.rule, item.level) for item in found], [("V18", "W")])
    check(f"no measurement for core.{base};" in found[0].text, found[0].text)
    report, _ = fit_report(platform, "bd", Catalog.for_root(tmp_path))
    if report is None:
        raise AssertionError("no report")
    check_equal(report["missing"], [f"core.{base}"])
    # Os 531 do perfil RV32I menos os 400 do núcleo.
    check_equal(report["logic"]["estimated"], 131)


def test_no_report_without_the_table(tmp_path: Path) -> None:
    """Uma família sem o arquivo não tem o que reportar."""
    write_catalog(tmp_path, _board())
    (tmp_path / "boards" / "calibration" / "fam.yaml").unlink()
    report, found = fit_report(
        _fit_platform(), "bd", Catalog.for_root(tmp_path)
    )
    check_equal(report, None)
    check_equal(found, [])
