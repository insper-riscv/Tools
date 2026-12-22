"""Testes do nível dos registros de diagnóstico."""

import logging

from support import check_equal

from riscv_tools.log_setup import configure, level_for


def test_the_default_level_shows_warnings_only() -> None:
    """Sem `-v` nem `-q`, só avisos e erros aparecem."""
    check_equal(level_for(0, 0), logging.WARNING)


def test_each_verbose_option_shows_more() -> None:
    """Um `-v` mostra informações e dois mostram a depuração."""
    check_equal(level_for(1, 0), logging.INFO)
    check_equal(level_for(2, 0), logging.DEBUG)
    check_equal(level_for(5, 0), logging.DEBUG)


def test_quiet_shows_errors_only() -> None:
    """`-q` deixa só os erros, e mais `-q` não desce além disso."""
    check_equal(level_for(0, 1), logging.ERROR)
    check_equal(level_for(0, 4), logging.ERROR)


def test_configure_sets_the_level_of_the_package_logger() -> None:
    """O logger do pacote recebe o nível escolhido."""
    check_equal(configure(2, 0), logging.DEBUG)
    check_equal(logging.getLogger("riscv_tools").level, logging.DEBUG)
    configure(0, 0)
