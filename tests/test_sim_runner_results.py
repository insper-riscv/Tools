"""sim_runner: um results.xml de outra execução não vale como resultado."""

from pathlib import Path

import pytest

from riscv_tools.sim_runner import core

_PASS_XML = (
    '<testsuites><testsuite><testcase name="old"/></testsuite></testsuites>'
)


class _CrashingRunner:
    """Imita um GHDL que aborta antes de escrever o results.xml."""

    def build(self, **_arguments: object) -> None:
        """Não constrói nada."""

    def test(self, **_arguments: object) -> None:
        """Encerra como o cocotb quando a simulação quebra."""
        raise SystemExit(1)


def test_a_stale_results_file_does_not_hide_a_crash(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A crash after an earlier PASS propagates, it is not a PASS."""

    def runner(_name: str) -> _CrashingRunner:
        return _CrashingRunner()

    monkeypatch.setattr(core, "get_runner", runner)
    (tmp_path / "results.xml").write_text(_PASS_XML, encoding="utf-8")
    with pytest.raises(SystemExit):
        core.run_test(
            toplevel="dut",
            vhdl_sources=[],
            ghdl_std="08",
            test_module="test_x",
            hex_path=tmp_path / "x.hex",
            test_name="x",
            build_dir=tmp_path,
        )
