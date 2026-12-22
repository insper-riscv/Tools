"""Testes do `riscv-tools check-names`."""

from pathlib import Path

import pytest
from support import check_equal, check_in

from riscv_tools import check_names
from riscv_tools.config_package.config_pkg import parse_overrides
from riscv_tools.process import run_tool


@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("a.vhd", "constant HAS_M : boolean := true;"),
        ("a.vhd", "add_if(IS_64, 64);"),
        ("a.h", "#if RV32_HAS_ZICSR"),
        ("a.vhd", "generic (has_icache : boolean);"),
        ("a.vhd", "constant FLASH_BASE : natural := 0;"),
        ("a.vhd", "o_flash_rden2 => rden,"),
        ("a.vhd", "i_ram_rdata => rdata,"),
        ("p.yaml", "  vhdl: {instr: FLASH, data: RAM}"),
        ("p.yaml", "    rom: BANK_A_PAYLOAD"),
        ("p.yaml", "flash:"),
        ("p.yaml", "  ram_base: 0x40000000"),
        ("Makefile", "VARIANTS := a:rom=external,ram=internal"),
        ("Makefile", "VARIANTS := a:ram=internal"),
        ("a.sh", "riscv-tools write-rom image.mif"),
        ("a.vhd", "icache_size_bits => 4096,"),
        ("a.vhd", "dcache_hit_latency => 1,"),
        ("a.vhd", "fast_icache_select => true,"),
        ("a.vhd", "bypass_page => DATA_LAST_PAGE"),
        ("a.vhd", "constant ICACHE_SIZE_BITS : positive := 4096;"),
        ("a.vhd", "flash_irq_id => 6,"),
        ("c.yaml", "  default_timeout_s: 15"),
        ("c.yaml", "extends: ../../Platform/config/internal.yaml"),
        ("c.yaml", "extends: ../../Platform/config/sdram.yaml"),
    ],
)
def test_an_earlier_name_is_found(name: str, line: str) -> None:
    """Cada tipo de nome antigo é recusado."""
    found = check_names.findings(line, name)
    check_equal(bool(found), True, line)


@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("p.yaml", "    - type: flash"),
        ("p.yaml", "  ram: {kind: M9K, bits: 9216}"),
        ("p.yaml", "    - {name: FLASH, id: 6}"),
        ("p.yaml", "  FLASH_CTRL:"),
        ("a.vhd", "o_flash_cmd_valid => valid, o_flash_buf_data => word,"),
        ("a.vhd", "o_ram_addr => tx_ram_raddr,"),
        ("a.vhd", "signal SDRAM_ADDR_BITS : natural;"),
        ("a.ld", "__ram_size = 4; __flash = 0;"),
        ("a.h", "#if defined(RV32_HAS_DISPLAY) || defined(RV32_HAS_TIMER)"),
        ("a.py", "if has_keys(board):"),
        ("c.yaml", "  default_timeout_seconds: 15"),
        ("c.yaml", "extends: ../../Platform/config/onchip.yaml"),
        ("a.vhd", "mem_l1d_bypass_page => DATA_LAST_PAGE"),
    ],
)
def test_a_technology_is_not_a_finding(name: str, line: str) -> None:
    """Chip FLASH, bloco de memória e periférico mantêm os nomes."""
    check_equal(check_names.findings(line, name), [])


def _repository(root: Path, files: dict[str, str]) -> None:
    """Escreve um repositório git com os arquivos adicionados."""
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    run_tool(["git", "-C", str(root), "init", "-q"], timeout=30)
    run_tool(["git", "-C", str(root), "add", "."], timeout=30)


def test_the_tracked_files_are_checked_but_the_excluded(
    tmp_path: Path,
) -> None:
    """O `tree.check_names.exclude` deixa um arquivo de fora."""
    _repository(
        tmp_path,
        {
            "a.vhd": "x <= HAS_M;\n",
            "old/b.vhd": "x <= HAS_M;\n",
            "vendor/c.vhd": "x <= HAS_M;\n",
            "paths.yaml": "tree: {check_names: {exclude: ['old/*']}}\n",
        },
    )
    found = check_names.check(tmp_path)
    check_equal([(f.path, f.line) for f in found], [("a.vhd", 1)])
    check_in("use ISA_M", str(found[0]))


def test_a_platform_with_an_earlier_name_is_not_read(tmp_path: Path) -> None:
    """A leitura para e diz o que escrever."""
    platform = tmp_path / "platform.yaml"
    platform.write_text("flash:\n  region: FLASH\n")
    with pytest.raises(ValueError, match="instr_banks"):
        check_names.refuse(platform)


def test_an_earlier_constant_is_not_a_variant() -> None:
    """O `--set` aceita só os nomes atuais."""
    with pytest.raises(ValueError, match="ISA_M"):
        parse_overrides(["HAS_M=true"])
