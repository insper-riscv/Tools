"""Teste de ponta a ponta do sim_runner.run_test com um GHDL real.

Cobre a cadeia toda (build do GHDL, simulação e leitura do results.xml)
num teste cocotb que passa e num que falha (fixtures/sim_min/). É pulado
se faltar o GHDL.
"""

import importlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_is, check_not_equal

from riscv_tools import sim_runner

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sim_min"
FIXTURES_LIB = Path(__file__).resolve().parent / "fixtures" / "sim_lib"
# O subprocesso do cocotb_tools.runner herda o PYTHONPATH do sys.path
# *deste* processo (ver cocotb_tools.runner.Simulator._set_env). Por
# isso o test_module abaixo pode usar nomes simples ("test_pass") quando
# isto está no sys.path, sem __init__.py nem pacotes com ponto.
sys.path.insert(0, str(FIXTURES))
sys.path.insert(0, str(FIXTURES_LIB))

# Biblioteca "helper", analisada à parte pelo
# sim_runner.build_libraries como uma biblioteca de fornecedor
# (altera_mf). Ela usa ieee.std_logic_unsigned, que o GHDL só aceita com
# -fsynopsys, e assim prova que sim.ghdl_flags chega à análise. Fica
# aqui, e não num .vhd versionado, porque imita código de terceiro, com
# um pacote que o guia de VHDL proíbe no código do projeto.
HELPER_VHDL = """\
library ieee;
use ieee.std_logic_1164.all;
use ieee.std_logic_unsigned.all;

package helper_pkg is
    function bump (v : std_logic_vector(7 downto 0)) return std_logic_vector;
end package helper_pkg;

package body helper_pkg is
    function bump (v : std_logic_vector(7 downto 0)) return std_logic_vector is
    begin
        return v + 1;
    end function bump;
end package body helper_pkg;
"""


def _helper_library(tmp_path: Path) -> dict[str, list[str]]:
    """Grava a biblioteca auxiliar e a descreve ao build_libraries."""
    source = tmp_path / "helper.vhd"
    source.write_text(HELPER_VHDL)
    return {"helper": [str(source)]}


def _have_cocotb() -> bool:
    try:
        importlib.import_module("cocotb_tools.runner")
    except ImportError:
        return False
    return True


pytestmark = pytest.mark.skipif(
    shutil.which("ghdl") is None or not _have_cocotb(),
    reason="needs ghdl on PATH and the 'sim' extra (cocotb) installed",
)


@pytest.fixture(name="dummy_hex")
def _dummy_hex_fixture(tmp_path: Path) -> Path:
    """Dá o caminho de um arquivo hex de preenchimento."""
    hex_path = tmp_path / "dummy.hex"
    hex_path.write_text("00000000\n")
    return hex_path


def test_sim_runner_reports_pass(tmp_path: Path, dummy_hex: Path) -> None:
    """O sim_runner relata sucesso."""
    passed = sim_runner.run_test(
        toplevel="dut",
        vhdl_sources=[str(FIXTURES / "dut.vhd")],
        ghdl_std="08",
        test_module="test_pass",
        hex_path=dummy_hex,
        test_name="test_pass",
        build_dir=tmp_path / "pass_build",
    )
    check_is(passed, True)


def test_sim_runner_reports_fail(tmp_path: Path, dummy_hex: Path) -> None:
    """O sim_runner relata falha."""
    passed = sim_runner.run_test(
        toplevel="dut",
        vhdl_sources=[str(FIXTURES / "dut.vhd")],
        ghdl_std="08",
        test_module="test_fail",
        hex_path=dummy_hex,
        test_name="test_fail",
        build_dir=tmp_path / "fail_build",
    )
    check_is(passed, False)


def test_sim_runner_parameters_reach_ghdl(
    tmp_path: Path, dummy_hex: Path
) -> None:
    # O generic cycles do dut.vhd vale 5 por padrão, e o test_pass passa
    # bem dentro do laço de 20 ciclos dele. Trocar para 50 por
    # `parameters` tem de fazer o mesmo teste falhar. Se `parameters`
    # não chegasse ao `-g` do GHDL (por exemplo, se ficasse no .build()
    # em vez do .test(), que o GHDL ignora em silêncio), cycles ficaria
    # no padrão e o teste passaria por engano.
    """Os parameters do sim_runner chegam ao GHDL."""
    passed = sim_runner.run_test(
        toplevel="dut",
        vhdl_sources=[str(FIXTURES / "dut.vhd")],
        ghdl_std="08",
        test_module="test_pass",
        hex_path=dummy_hex,
        test_name="test_pass_slow",
        build_dir=tmp_path / "params_build",
        parameters={"cycles": "50"},
    )
    check_is(passed, False)


def _run_lib_test(
    tmp_path: Path,
    dummy_hex: Path,
    *,
    flags: list[str],
    with_data: bool = True,
    expected: int = 43,
) -> bool:
    data = tmp_path / "value.txt"
    data.write_text("42\n")
    libraries_dir = tmp_path / "libraries"
    sim_runner.build_libraries(
        _helper_library(tmp_path),
        "08",
        flags,
        libraries_dir,
    )
    return sim_runner.run_test(
        toplevel="dut",
        vhdl_sources=[str(FIXTURES_LIB / "dut.vhd")],
        ghdl_std="08",
        test_module="test_lib",
        hex_path=dummy_hex,
        test_name="test_lib",
        build_dir=tmp_path / "lib_build",
        ghdl_flags=flags,
        libraries_dir=libraries_dir,
        run_files={"data.txt": data} if with_data else {},
        extra_env={"EXPECTED": str(expected)},
    )


def test_sim_runner_libraries_flags_run_files_and_env(
    tmp_path: Path, dummy_hex: Path
) -> None:
    # O 42 vem do data.txt, copiado para a pasta da execução. O +1 vem
    # de helper.bump, numa biblioteca analisada à parte e achada por -P,
    # que só analisa com -fsynopsys. EXPECTED chega ao módulo cocotb
    # como variável de ambiente.
    """Bibliotecas, flags, arquivos e ambiente chegam ao sim_runner."""
    check_is(_run_lib_test(tmp_path, dummy_hex, flags=["-fsynopsys"]), True)


def test_sim_runner_env_reaches_the_test_module(
    tmp_path: Path, dummy_hex: Path
) -> None:
    """O ambiente do sim_runner chega ao módulo de teste."""
    check_is(
        _run_lib_test(tmp_path, dummy_hex, flags=["-fsynopsys"], expected=99),
        False,
    )


def test_build_libraries_needs_the_flags_the_library_needs(
    tmp_path: Path,
) -> None:
    """build_libraries precisa das flags que a biblioteca pede."""
    with pytest.raises(subprocess.CalledProcessError):
        sim_runner.build_libraries(
            _helper_library(tmp_path),
            "08",
            [],
            tmp_path / "libraries",
        )


def test_expand_env_replaces_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A expansão de ambiente substitui as variáveis."""
    monkeypatch.setenv("SIM_TEST_DIR", "/opt/quartus")

    check_equal(sim_runner.expand_env("$SIM_TEST_DIR/eda"), "/opt/quartus/eda")
    check_equal(
        sim_runner.expand_env("${SIM_TEST_DIR}/eda"), "/opt/quartus/eda"
    )


def test_expand_env_rejects_an_unset_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A expansão de ambiente recusa variável não definida."""
    monkeypatch.delenv("SIM_TEST_UNSET", raising=False)

    with pytest.raises(SystemExit, match="SIM_TEST_UNSET"):
        sim_runner.expand_env("$SIM_TEST_UNSET/eda")


def test_run_suite_isolates_work_directories_by_simulation_profile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A suíte separa as pastas de trabalho por perfil de simulação."""
    work_dirs: list[Path] = []

    def fake_run_test(**kwargs: Any) -> bool:
        work_dirs.append(kwargs["build_dir"])
        return True

    def fake_extend_python_path(_root: Path, _entries: list[str]) -> None:
        pass

    monkeypatch.setattr("riscv_tools.sim_runner.suite.run_test", fake_run_test)
    monkeypatch.setattr(
        "riscv_tools.sim_runner.suite.extend_python_path",
        fake_extend_python_path,
    )

    def config(ghdl_flags: list[str]) -> dict[str, Any]:
        return {
            "memory": {"data_base": 0},
            "sim": {
                "toplevel": "core/sim",
                "vhdl_sources": [],
                "test_module": "unused",
                "python_path": [],
                "ghdl_std": "08",
                "image": "hex",
                "ghdl_flags": ghdl_flags,
                "libraries": {},
                "parameters": {},
                "run_files": {},
                "env": {},
            },
        }

    manifest = [{"name": "same-test", "march": "rv32i", "hex": "dummy.hex"}]
    base = tmp_path / "sim_work"
    sim_runner.run_suite(config([]), manifest, tmp_path, base)
    sim_runner.run_suite(config(["-frelaxed"]), manifest, tmp_path, base)
    sim_runner.run_suite(config([]), manifest, tmp_path, base)

    check_equal(len(work_dirs), 3)
    first, second, repeated = work_dirs[0], work_dirs[1], work_dirs[2]
    check_equal(first, repeated)
    check_not_equal(first, second)
    check(first.name == second.name == "same-test")
    check(first.parent.parent == second.parent.parent == base)
    check(first.parent.name.startswith("core-sim-"))
    check(second.parent.name.startswith("core-sim-"))
