"""mem_validator: a base dos endereços e linhas com vários valores."""

from pathlib import Path

import pytest

from riscv_tools.mem_validator import parse_mif_words

_MIF = (
    "DEPTH=32;\nWIDTH=32;\n{radix}DATA_RADIX=HEX;\nCONTENT BEGIN\n{body}END;\n"
)


@pytest.mark.parametrize(
    ("radix", "address", "word"),
    [
        ("", "10", 16),
        ("ADDRESS_RADIX=HEX;\n", "10", 16),
        ("ADDRESS_RADIX=DEC;\n", "10", 10),
        ("ADDRESS_RADIX=UNS;\n", "10", 10),
        ("ADDRESS_RADIX=OCT;\n", "10", 8),
    ],
)
def test_the_addresses_follow_their_radix(
    tmp_path: Path, radix: str, address: str, word: int
) -> None:
    """ADDRESS_RADIX vale para linhas avulsas e para faixas."""
    mif = tmp_path / "a.mif"
    body = f"{address} : AB;\n[{address}..{address}] : AB;\n"
    mif.write_text(_MIF.format(radix=radix, body=body))
    assert parse_mif_words(mif) == {word: 0xAB}


def test_a_line_with_several_values_fills_consecutive_words(
    tmp_path: Path,
) -> None:
    """`ADDR : V0 V1 V2;` e duas instruções na mesma linha."""
    mif = tmp_path / "a.mif"
    body = "0 : 1 2\n  3; 8 : 4; 9 : 5; -- fim\n[C..E] : 6 7;\n"
    mif.write_text(_MIF.format(radix="", body=body))
    assert parse_mif_words(mif) == {
        0: 1,
        1: 2,
        2: 3,
        8: 4,
        9: 5,
        12: 6,
        13: 7,
        14: 6,
    }


def test_an_unknown_address_radix_is_refused(tmp_path: Path) -> None:
    """Uma base que o Quartus não tem é um erro."""
    mif = tmp_path / "a.mif"
    mif.write_text(_MIF.format(radix="ADDRESS_RADIX=XYZ;\n", body=""))
    with pytest.raises(ValueError, match="ADDRESS_RADIX"):
        parse_mif_words(mif)
