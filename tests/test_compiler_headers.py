"""Testes de compiler_headers."""

import pytest
from support import check_equal

from riscv_tools.compiler.__config__ import DEFAULTS
from riscv_tools.compiler.build import (
    C_STANDARD_FLAGS,
    abi_for,
    optimize_flags,
)
from riscv_tools.compiler.headers import canonical_march, parse_header

ISA = DEFAULTS["isa"]


def test_canonical_march_no_ext() -> None:
    """A march canônica sem extensão."""
    check_equal(canonical_march(ISA, ""), "rv32i")


def test_canonical_march_single_ext() -> None:
    """A march canônica com uma extensão."""
    check_equal(canonical_march(ISA, "M"), "rv32im")


def test_canonical_march_order_independent() -> None:
    """A march canônica não depende da ordem."""
    check_equal(canonical_march(ISA, "M,A"), canonical_march(ISA, "A,M"))
    check_equal(canonical_march(ISA, "A,M"), "rv32ima")


def test_canonical_march_multi_letter_ext() -> None:
    """A march canônica com extensão de várias letras."""
    check_equal(canonical_march(ISA, "Zicsr"), "rv32i_zicsr")
    check_equal(canonical_march(ISA, "M,Zicsr"), "rv32im_zicsr")


def test_canonical_march_multi_letter_sorted_and_order_independent() -> None:
    """Extensões de várias letras saem ordenadas em qualquer ordem."""
    check_equal(
        canonical_march(ISA, "Zifencei,M,Zicsr"), "rv32im_zicsr_zifencei"
    )
    check_equal(
        canonical_march(ISA, "Zicsr,Zifencei,M"), "rv32im_zicsr_zifencei"
    )


def test_canonical_march_unknown_single_letter_still_rejected() -> None:
    """Uma letra desconhecida continua rejeitada."""
    with pytest.raises(ValueError):
        canonical_march(ISA, "M,K")


def test_parse_header_defaults() -> None:
    """Os padrões da leitura do cabeçalho."""
    march, kind, timeout_s = parse_header(
        ISA, 15, "int main(void) { return 0; }"
    )
    check_equal(march, "rv32i")
    check_equal(kind, "unit")
    check_equal(timeout_s, 15.0)


def test_parse_header_all_fields() -> None:
    """A leitura do cabeçalho com todos os campos."""
    text = "// RV32_EXT: M\n// RV32_TEST_KIND: memory\n// RV32_TIMEOUT_S: 30\n"
    march, kind, timeout_s = parse_header(ISA, 15, text)
    check_equal(march, "rv32im")
    check_equal(kind, "memory")
    check_equal(timeout_s, 30.0)


def test_abi_follows_the_base_isa() -> None:
    """Programas RV32E usam a ABI `ilp32e` e os demais `ilp32`."""
    check_equal(abi_for("rv32e"), "ilp32e")
    check_equal(abi_for("rv32em_zicsr"), "ilp32e")
    check_equal(abi_for("rv32im"), "ilp32")
    check_equal(
        optimize_flags("rv32e"),
        ["-march=rv32e", "-mabi=ilp32e", "-Os", "-g", *C_STANDARD_FLAGS],
    )


def test_c_standard_flags_hold_gnu23_and_no_warning() -> None:
    """Todo compile C pede o gnu23 e falha em qualquer aviso."""
    check_equal(
        C_STANDARD_FLAGS, ["-std=gnu23", "-Wall", "-Wextra", "-Werror"]
    )
