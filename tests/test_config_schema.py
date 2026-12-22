"""Testes do esquema tipado do `config.yaml`."""

from pathlib import Path

import pytest
from support import check_equal, check_in

from riscv_tools.config_files import read_project_config
from riscv_tools.config_schema import (
    ConfigValueError,
    CxxBuild,
    key_lines,
    typed_section,
    validate_config,
    view,
)
from riscv_tools.config_section import ConfigKeyError
from riscv_tools.config_views import DataMemory, InstrMemory


def _write(path: Path, text: str) -> Path:
    """Grava o arquivo e o devolve."""
    path.write_text(text, encoding="utf-8")
    return path


def test_a_wrong_type_names_the_file_the_line_and_the_key(
    tmp_path: Path,
) -> None:
    """O erro de tipo cita arquivo, linha, chave e o que se esperava."""
    path = _write(
        tmp_path / "config.yaml", ("toolchain:\n  gcc: gcc\n  cxx: maybe\n")
    )
    with pytest.raises(ConfigValueError) as caught:
        read_project_config(path, ())
    message = str(caught.value)
    check_in("config.yaml:3", message)
    check_in("`toolchain.cxx` must be bool", message)


def test_a_misspelled_key_of_a_closed_section_lists_the_known_ones(
    tmp_path: Path,
) -> None:
    """Uma chave desconhecida de seção fechada é recusada."""
    path = _write(tmp_path / "config.yaml", "toolchain:\n  gcc_path: x\n")
    with pytest.raises(ConfigValueError, match=r"toolchain\.gcc_path.*known"):
        read_project_config(path, ())


def test_an_open_section_accepts_keys_of_other_modules(
    tmp_path: Path,
) -> None:
    """Em `paths` e `memory` só as chaves do esquema são tipadas."""
    path = _write(
        tmp_path / "config.yaml", "paths:\n  boot_memory: x\nmemory:\n  a: 1\n"
    )
    check_equal(read_project_config(path, ())["paths"]["boot_memory"], "x")


def test_a_bool_is_not_an_int() -> None:
    """Um `true` onde se espera número é recusado."""
    with pytest.raises(ConfigValueError, match=r"memory\.instr_words"):
        validate_config({"memory": {"instr_words": True}}, "x.yaml")


def test_key_lines_maps_nested_keys() -> None:
    """A linha de cada chave aninhada é achada."""
    lines = key_lines("a:\n  b: 1\n  c:\n    d: 2\n")
    check_equal(lines, {"a": 1, "a.b": 2, "a.c": 3, "a.c.d": 4})


def test_typed_section_fills_the_defaults() -> None:
    """A seção tipada traz os padrões onde o arquivo calou."""
    section = typed_section(
        {"toolchain": {"cxx": True}}, "toolchain", CxxBuild
    )
    check_equal(section, CxxBuild(cxx=True))


def test_an_unknown_section_name_is_refused() -> None:
    """Pedir uma seção sem esquema é um erro nomeado."""
    with pytest.raises(ConfigValueError, match="not a typed"):
        typed_section({}, "nope", CxxBuild)


def test_a_view_names_the_missing_required_key() -> None:
    """Uma chave exigida que falta é nomeada com a seção."""
    with pytest.raises(ConfigKeyError, match="`data_words` in `memory`"):
        view({"memory": {"data_base": 0}}, "memory", DataMemory)


def test_a_view_keeps_the_defaults_of_optional_keys() -> None:
    """Uma chave opcional que falta fica com o padrão da dataclass."""
    memory = view(
        {"memory": {"instr_base": 0, "instr_words": 4}}, "memory", InstrMemory
    )
    check_equal(memory, InstrMemory(0, 4, None))


def test_a_view_refuses_a_key_of_the_wrong_type() -> None:
    """O tipo da chave exigida é conferido."""
    with pytest.raises(ConfigValueError, match=r"memory\.data_base"):
        view(
            {"memory": {"data_base": "x", "data_words": 1}},
            "memory",
            DataMemory,
        )
