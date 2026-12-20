"""Teste de ponta a ponta do generate_golden com Spike e GCC reais.

Cobre a cadeia inteira (compilar, rodar no Spike até o tohost, ler a
assinatura, emitir o JSON golden) para um teste C e um teste asm
(fixtures/htif_min/). É pulado se faltar uma das ferramentas.
"""

import json
import shutil
from pathlib import Path

import pytest
from support import check, check_equal, check_is_not, link_bare, require_str

from riscv_tools.golden_generator import (
    generate_golden,
    symbol_range,
    write_golden_json,
)
from riscv_tools.spike_exec import SpikeTarget

GCC = "riscv32-unknown-elf-gcc"
NM = "riscv32-unknown-elf-nm"
ISA = "rv32im"

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "htif_min"
SPIKE_BIN = shutil.which("spike")

pytestmark = pytest.mark.skipif(
    shutil.which(GCC) is None or SPIKE_BIN is None,
    reason=f"needs {GCC} and spike on PATH (see insper-riscv/Infra)",
)

# Endereço que as fixtures escrevem e o valor que cada uma deve deixar
# lá; veja pass_c.c e pass_asm.S.
ADDR = 0x80000100
EXPECTED = {
    "pass_c.c": 0xAABBCCDD,
    "pass_asm.S": 0x11223344,
}


def _compile(source: Path, tmp_path: Path) -> Path:
    elf = tmp_path / f"{source.stem}.elf"
    link_bare(
        [FIXTURES / "crt0.S", source],
        FIXTURES / "link.ld",
        elf,
        march=ISA,
        flags=["-Os", "-ffreestanding"],
    )
    return elf


def _target() -> SpikeTarget:
    # A presença é garantida pelo skipif do pytestmark acima.
    return SpikeTarget(
        spike_bin=require_str(SPIKE_BIN),
        nm_bin=NM,
        isa=ISA,
        mem_regions=[(0x80000000, 0x10000)],
        tohost_symbol="tohost",
    )


@pytest.mark.parametrize("source_name", ["pass_c.c", "pass_asm.S"])
def test_generate_golden_reads_back_expected_bytes(
    source_name: str, tmp_path: Path
) -> None:
    """O `generate_golden` lê de volta os bytes esperados."""
    check_is_not(SPIKE_BIN, None)  # garantido pelo skipif do pytestmark
    elf = _compile(FIXTURES / source_name, tmp_path)

    golden = generate_golden(
        _target(),
        elf,
        (ADDR, ADDR + 4),
    )

    expected_word = EXPECTED[source_name]
    expected_bytes = {
        ADDR + i: (expected_word >> (8 * i)) & 0xFF for i in range(4)
    }
    check_equal(golden, expected_bytes)


def test_generate_golden_json_round_trips_through_compare(
    tmp_path: Path,
) -> None:
    """Exercita o caminho completo que a CLI usa.

    Igual ao anterior, mas grava o JSON golden em disco e o relê com
    json.loads, como faria uma pessoa ou a CI, confirmando que o
    próprio arquivo (e não só o dict em memória) está certo.
    """
    check_is_not(SPIKE_BIN, None)  # garantido pelo skipif do pytestmark
    elf = _compile(FIXTURES / "pass_c.c", tmp_path)

    golden = generate_golden(
        _target(),
        elf,
        (ADDR, ADDR + 4),
    )
    out_path = tmp_path / "golden.json"
    write_golden_json(golden, out_path)

    check(out_path.is_file())
    on_disk = json.loads(out_path.read_text())
    check_equal({int(k, 16): v for k, v in on_disk.items()}, golden)
    check_equal(
        on_disk[f"0x{ADDR:08X}"], 0xDD
    )  # byte baixo de 0xAABBCCDD, little-endian


def test_symbol_range_resolves_address_and_size(tmp_path: Path) -> None:
    """O symbol_range resolve o endereço e o tamanho de um global.

    O pass_c_symbol.c declara `volatile unsigned int results[2]`, um
    objeto de 8 bytes, sem endereço explícito, ao contrário do
    ponteiro fixo 0x80000100 das outras fixtures. Prova que o --symbol
    não exige nenhuma conta de endereço de quem chama, só um nome.
    """
    elf = _compile(FIXTURES / "pass_c_symbol.c", tmp_path)
    start, end = symbol_range(NM, elf, "results")
    check_equal(end - start, 8)  # 2 * sizeof(unsigned int)


def test_generate_golden_by_symbol_matches_explicit_start_end(
    tmp_path: Path,
) -> None:
    """O generate_golden com o symbol_range bate com a faixa escolhida.

    Cruza o caminho --symbol com o caminho --start/--end já existente
    na mesma fixture, em vez de só confiar na conta de endereço e
    tamanho do symbol_range isolada.
    """
    check_is_not(SPIKE_BIN, None)  # garantido pelo skipif do pytestmark
    elf = _compile(FIXTURES / "pass_c_symbol.c", tmp_path)
    start, end = symbol_range(NM, elf, "results")

    golden = generate_golden(
        _target(),
        elf,
        (start, end),
    )

    expected_words = [0xAABBCCDD, 0x11223344]
    expected_bytes = {
        start + 4 * i + b: (word >> (8 * b)) & 0xFF
        for i, word in enumerate(expected_words)
        for b in range(4)
    }
    check_equal(golden, expected_bytes)


def test_generate_golden_rounds_a_partial_word_range_up(
    tmp_path: Path,
) -> None:
    """O `generate_golden` arredonda para cima uma palavra parcial."""
    check_is_not(SPIKE_BIN, None)  # garantido pelo skipif do pytestmark
    elf = _compile(FIXTURES / "pass_asm.S", tmp_path)

    golden = generate_golden(
        _target(),
        elf,
        (ADDR, ADDR + 1),
    )

    check_equal(
        golden, {ADDR + i: (0x11223344 >> (8 * i)) & 0xFF for i in range(4)}
    )
