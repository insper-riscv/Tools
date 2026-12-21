"""Fixtures compartilhadas por toda a suíte de testes."""

import os
import re
import tempfile
from collections.abc import Callable, Generator, Iterator
from pathlib import Path

import pytest
from support import link_bare

from riscv_tools.memory_map import set_override
from riscv_tools.process import TRUSTED_DIRS_VAR


@pytest.fixture
def build_bare_elf(
    tmp_path: Path,
) -> Callable[[str, str], Path]:
    """Retorna uma função que liga assembly e um script em um ELF."""

    def build(asm: str, script: str) -> Path:
        """Grava o asm e o script em tmp_path e depois os liga."""
        src = tmp_path / "bare.S"
        src.write_text(asm)
        ld = tmp_path / "bare.ld"
        ld.write_text(script)
        elf = tmp_path / "bare.elf"
        link_bare([src], ld, elf)
        return elf

    return build


REQUIRE_TOOLS = "RISCV_TOOLS_REQUIRE_TOOLS"
# Os motivos de pulo que dizem "falta uma ferramenta externa". A
# libstdc++ fica de fora: a imagem não a traz, e o pacote gera a
# biblioteca por perfil sob demanda.
MISSING_TOOL = re.compile(r"^(?!.*libstdc\+\+).*(\bneeds\b|not installed)")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Reprova o pulo por falta de ferramenta, se o ambiente exige.

    Com `RISCV_TOOLS_REQUIRE_TOOLS` ligada (a imagem de testes liga),
    um pulo cujo motivo diz que falta uma ferramenta vira falha, para
    uma regressão da imagem não deixar a suíte verde sem rodar testes.
    """
    report = yield
    excinfo = call.excinfo
    if (
        os.environ.get(REQUIRE_TOOLS)
        and excinfo is not None
        and excinfo.errisinstance(pytest.skip.Exception)
        and MISSING_TOOL.search(str(excinfo.value))
    ):
        report.outcome = "failed"
        report.longrepr = (
            f"{item.nodeid}: {REQUIRE_TOOLS} is set but the test was "
            f"skipped: {excinfo.value}"
        )
    return report


@pytest.fixture(autouse=True)
def reset_profile_override() -> Iterator[None]:
    """Executa cada teste com o perfil que a sua plataforma nomeia."""
    set_override(None)
    yield
    set_override(None)


@pytest.fixture(autouse=True)
def trust_the_temporary_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deixa os programas de teste, gravados em `tmp_path`, rodarem."""
    monkeypatch.setenv(TRUSTED_DIRS_VAR, tempfile.gettempdir())
