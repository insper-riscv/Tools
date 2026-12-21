"""Testes de `config_section` e da chave ausente em `load_config`."""

from pathlib import Path
from typing import Any

import pytest
from support import check_equal, check_in, check_is_not

from riscv_tools.cli.errors import EXPECTED
from riscv_tools.config_section import (
    ConfigKeyError,
    ConfigSection,
    as_section,
)
from riscv_tools.settings import load_config


def _read(section: dict[str, Any], key: str) -> object:
    """Lê uma chave, como o código dos comandos faz."""
    return section[key]


def test_a_missing_key_names_the_section_and_the_key() -> None:
    """A chave ausente de uma seção aninhada diz onde devia estar."""
    cfg = as_section({"toolchain": {"gcc": "gcc"}})
    with pytest.raises(ConfigKeyError) as caught:
        _read(cfg["toolchain"], "gxx")
    check_equal(str(caught.value), "missing config key `gxx` in `toolchain`")


def test_a_missing_top_level_key_names_the_top_level() -> None:
    """Na raiz, a mensagem diz que é o nível de cima."""
    with pytest.raises(ConfigKeyError, match="in the top level"):
        _read(as_section({}), "quartus")


def test_the_error_is_a_key_error_and_an_expected_failure() -> None:
    """O erro é um `KeyError` e também um `ValueError` esperado."""
    error = ConfigKeyError("missing config key `x` in the top level")
    check_in(KeyError, type(error).__mro__)
    check_in(ValueError, type(error).__mro__)
    check_in(ValueError, EXPECTED)


def test_nested_dicts_become_sections_and_other_values_stay() -> None:
    """Só os dicts viram seção; o resto passa como está."""
    source: dict[str, Any] = {"a": {"b": {"c": 1}}, "items": [1, 2]}
    cfg = as_section(source)
    check_equal(cfg, source)
    check_is_not(cfg["a"]["b"], source["a"]["b"])
    check_equal(cfg["a"]["b"].path, "a.b")
    check_equal(cfg["items"], [1, 2])
    check_equal(ConfigSection().get("x"), None)


def test_load_config_reports_a_missing_key(tmp_path: Path) -> None:
    """A configuração carregada nomeia a chave ausente."""
    (tmp_path / "config.yaml").write_text("sim:\n  toplevel: core_sim\n")
    cfg = load_config(tmp_path / "config.yaml")
    with pytest.raises(ConfigKeyError, match="`nonexistent` in `sim`"):
        _read(cfg["sim"], "nonexistent")
