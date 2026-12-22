"""Testes da casca do ADC do MAX 10, do IP de fornecedor e dos pinos."""

from pathlib import Path

import yaml
from peripherals_support import request

from riscv_tools.board_check import check_platform
from riscv_tools.board_generate import Generated, GenerateRequest, generate
from riscv_tools.board_generate.vendor_ip import vendor_ip
from riscv_tools.memory_map.platform_format import normalize
from riscv_tools.process import NO_LIMIT, run_tool

PLATFORM = {
    "peripherals": [{"name": "A", "kind": "adc", "chip": "max10", "base": 0}]
}
SOURCES = (
    "../../Peripherals/src/ADC/soc/max10_adc.vhd",
    "../../Peripherals/src/ADC/max10/max10_adc_ip.vhd",
)


def _edit(path: Path, old: str, new: str) -> None:
    """Troca um texto num arquivo do exemplo."""
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )


def _text(result: Generated, suffix: str) -> str:
    """Junta as linhas do arquivo gerado com o sufixo."""
    name = next(n for n in result.files if n.endswith(suffix))
    return " ".join(result.files[name].split())


def _with_sources(req: GenerateRequest) -> GenerateRequest:
    """Dá ao pedido os fontes que têm a instância do ADC."""
    return GenerateRequest(
        req.platform_file,
        req.board,
        req.boards_dir,
        req.chips_dir,
        SOURCES,
        req.accept_inferred,
    )


def test_the_ip_is_recognised_by_the_file_that_instances_it() -> None:
    """A linha do `.qip` e o script apontam para o gerador."""
    found = vendor_ip(SOURCES, PLATFORM)
    assert found.qsf_lines == (
        (
            "set_global_assignment -name QIP_FILE "
            "max10_adc_core/synthesis/max10_adc_core.qip",
        )
    )
    script = found.files["generate_ip.sh"]
    assert '"$here"/../../Peripherals/src/ADC/max10/ip/generate.sh' in script


def test_no_ip_without_the_instance() -> None:
    """Fontes sem o arquivo não somam nada ao projeto."""
    found = vendor_ip(("a.vhd", "b.v"), PLATFORM)
    assert not vendor_ip(SOURCES, {}).qsf_lines
    assert not found.qsf_lines
    assert not found.files


def test_the_ip_script_does_not_expand_the_generator_path(
    tmp_path: Path,
) -> None:
    """Uma pasta chamada `$(...)` é pasta, não comando."""
    found = vendor_ip(("$(touch ran)/max10_adc_ip.vhd",), PLATFORM)
    script = tmp_path / "generate_ip.sh"
    script.write_text(found.files["generate_ip.sh"], encoding="utf-8")
    run_tool(
        ["bash", str(script)],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        timeout=NO_LIMIT,
    )
    assert not (tmp_path / "ran").exists()


def test_the_project_carries_the_ip(tmp_path: Path) -> None:
    """O `.qsf` inclui o `.qip` e o script é gravado."""
    result = generate(_with_sources(request(tmp_path, "adc")))
    qsf = _text(result, ".qsf")
    assert "QIP_FILE max10_adc_core/synthesis/max10_adc_core.qip" in qsf
    assert "generate_ip.sh" in " ".join(result.files)
    assert "ADC_CLK_10" in qsf


def test_a_project_without_the_adc_has_no_ip(tmp_path: Path) -> None:
    """As outras plataformas não ganham a linha nem o script."""
    result = generate(_with_sources(request(tmp_path, "ir")))
    assert "generate_ip.sh" not in " ".join(result.files)
    assert "QIP_FILE max10" not in _text(result, ".qsf")


def test_the_sdc_has_the_10_mhz_clock(tmp_path: Path) -> None:
    """ADC_CLK_10 é um relógio de 100 ns, assíncrono ao SoC."""
    sdc = _text(generate(request(tmp_path, "adc")), ".sdc")
    assert "create_clock -name ADC_CLK_10 -period 100.000" in sdc
    assert (
        "set_clock_groups -asynchronous -group [get_clocks {ADC_CLK_10" in sdc
    )


def test_the_usb_dma_pins_are_optional(tmp_path: Path) -> None:
    """Sem `dreq` e `dack` a entidade os amarra."""
    text = _text(generate(request(tmp_path, "usb")), "_top.vhd")
    assert "i_otg_dreq => '0'" in text
    assert "o_otg_dack => open" in text


def test_the_usb_dma_pins_are_wired_when_the_board_has_them(
    tmp_path: Path,
) -> None:
    """Um papel que cita `dreq` e `dack` chega à entidade."""
    req = request(tmp_path, "usb")
    board = req.boards_dir / "example" / "board.yaml"
    both = "int: OTG_INT, dreq: OTG_DREQ, dack: OTG_DACK}"
    _edit(board, "int: OTG_INT}", both)
    text = _text(generate(req), "_top.vhd")
    assert "i_otg_dreq => OTG_DREQ" in text
    assert "o_otg_dack => OTG_DACK" in text


def test_two_peripherals_on_one_pin_are_an_error(tmp_path: Path) -> None:
    """O par I2C dividido entre a EEPROM e o ADXL345 é V25."""
    req = request(tmp_path, "adxl345")
    board = req.boards_dir / "example" / "board.yaml"
    shared = "sclk: I2C_SCLK, mosi: I2C_SDAT,"
    _edit(board, "sclk: ADXL_SCLK, mosi: ADXL_SDI,", shared)
    eep = "  EEP: {kind: i2c, instance: 1, base: 0x8000C100}\n  ACCEL:"
    _edit(req.platform_file, "  ACCEL:", eep)
    platform = yaml.safe_load(req.platform_file.read_text(encoding="utf-8"))
    normalize(platform, req.platform_file)
    found = check_platform(platform, tmp_path, accept_inferred_pins=True)
    texts = [str(f) for f in found if f.rule == "V25"]
    assert any("I2C_SCLK" in t and "EEP" in t and "ACCEL" in t for t in texts)
    assert any("I2C_SDAT" in t for t in texts)
