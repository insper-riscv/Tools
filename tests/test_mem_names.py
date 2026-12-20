"""Achar as instâncias do editor de memória pelo nome."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal

from riscv_tools import mem_edit, quartus_program, ram_target
from riscv_tools.jtag import JtagLink
from riscv_tools.mem_edit import names as names_core

LINK = JtagLink(hardware_name="cable", device_name="device")

# A lista de uma placa cuja ROM o editor cortou para INST.
LISTING = (
    "MEM 0 65536 32 RW ROM/RAM INST\n"
    "MEM 1 4096 32 RW ROM/RAM INST\n"
    "MEM 2 8192 32 RW ROM/RAM DATA\n"
    "COUNT=3\n"
)
SPLIT = (
    "MEM 0 1024 32 RW ROM/RAM INST\nMEM 1 8192 32 RW ROM/RAM DATA\nCOUNT=2\n"
)


@dataclass
class FakeListing:
    """Faz as vezes do run_tcl: conta as chamadas e responde a lista."""

    text: str
    calls: list[tuple[Any, ...]] = field(default_factory=list[tuple[Any, ...]])

    def __call__(self, _link: JtagLink, script: str, *args: Any) -> Any:
        """Registra a chamada e responde como o script responderia."""
        self.calls.append((script, *args))
        return type("Completed", (), {"stdout": self.text})()


def serve(monkeypatch: pytest.MonkeyPatch, text: str) -> FakeListing:
    """Faz a lista da placa vir do falso."""
    mem_edit.invalidate()
    fake = FakeListing(text)
    monkeypatch.setattr(names_core, "run_tcl", fake)
    return fake


@pytest.fixture(autouse=True)
def clean_listings() -> None:
    """Começa e termina cada teste sem lista guardada."""
    mem_edit.invalidate()


def test_parse_listing_reads_every_field() -> None:
    """A análise da lista lê todos os campos."""
    found = names_core.parse_listing(LISTING)
    check_equal(
        found[2],
        mem_edit.MemInstance(index=2, depth=8192, width=32, name="DATA"),
    )
    check_equal([inst.name for inst in found], ["INST", "INST", "DATA"])


def test_parse_listing_accepts_an_unnamed_instance() -> None:
    """A análise da lista aceita uma instância sem nome."""
    found = names_core.parse_listing("MEM 0 16 8 W CONSTANT\nCOUNT=1\n")
    check_equal(found[0].name, "")


def test_parse_listing_rejects_a_cut_output() -> None:
    """A análise da lista recusa uma saída cortada."""
    with pytest.raises(RuntimeError):
        names_core.parse_listing("MEM 0 16 8 W CONSTANT\n")
    with pytest.raises(RuntimeError):
        names_core.parse_listing("MEM 0 16 8 W CONSTANT\nCOUNT=2\n")


def test_ram_resolves_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """A RAM é resolvida pelo nome."""
    serve(monkeypatch, SPLIT)
    cfg = {"quartus": {"data_mem_name": "DATA", "data_mem_instance": 9}}
    check_equal(mem_edit.ram_instance(LINK, cfg), 1)


def test_rom_resolves_by_name_in_the_order_of_the_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ROM é resolvida pelo nome, na ordem dos nomes."""
    serve(
        monkeypatch,
        "MEM 0 8 32 RW ROM/RAM DATA\nMEM 1 8 32 RW ROM/RAM AAAA\n"
        "MEM 2 8 32 RW ROM/RAM BBB\nCOUNT=3\n",
    )
    cfg = {"quartus": {"instr_mem_names": ["BBB", "AAAA"]}}
    check_equal(mem_edit.rom_instances(LINK, cfg), [2, 1])


def test_name_cut_by_the_editor_matches_the_long_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nome cortado pelo editor casa com os nomes longos."""
    serve(monkeypatch, LISTING)
    cfg = {"quartus": {"instr_mem_names": ["INST", "INST_MEM"]}}
    check_equal(mem_edit.rom_instances(LINK, cfg), [0, 1])


def test_short_listed_name_is_not_a_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Um nome listado inteiro só casa consigo mesmo."""
    serve(monkeypatch, "MEM 0 8 32 RW ROM/RAM ABC\nCOUNT=1\n")
    with pytest.raises(mem_edit.MemNameError):
        mem_edit.ram_instance(LINK, {"quartus": {"data_mem_name": "ABCX"}})


def test_missing_name_lists_the_instances(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nome ausente faz listar as instâncias."""
    serve(monkeypatch, SPLIT)
    cfg = {"quartus": {"instr_mem_names": ["INST", "BOOT"]}}
    with pytest.raises(mem_edit.MemNameError) as caught:
        mem_edit.rom_instances(LINK, cfg)
    message = str(caught.value)
    check("'BOOT'" in message)
    check("INST (index 0, 1024x32)" in message)
    check("DATA (index 1, 8192x32)" in message)


def test_missing_name_on_an_empty_board(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nome ausente numa placa vazia diz que ela não tem instâncias."""
    serve(monkeypatch, "COUNT=0\n")
    with pytest.raises(mem_edit.MemNameError, match="no editable memory"):
        mem_edit.ram_instance(LINK, {"quartus": {"data_mem_name": "DATA"}})


def test_ambiguous_ram_name_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nome de RAM ambíguo é recusado."""
    serve(monkeypatch, LISTING)
    with pytest.raises(mem_edit.MemNameError, match="2 instances"):
        mem_edit.ram_instance(LINK, {"quartus": {"data_mem_name": "INST"}})


def test_name_wins_over_the_index(monkeypatch: pytest.MonkeyPatch) -> None:
    """O nome vale mais que o índice."""
    serve(monkeypatch, SPLIT)
    cfg = {
        "quartus": {
            "instr_mem_names": ["INST"],
            "instr_mem_instances": [5],
            "data_mem_name": "DATA",
            "data_mem_instance": 7,
        }
    }
    check_equal(mem_edit.rom_instances(LINK, cfg), [0])
    check_equal(mem_edit.ram_instance(LINK, cfg), 1)


def test_indices_still_work_without_asking_the_board(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Índices continuam valendo sem consultar a placa."""
    fake = serve(monkeypatch, SPLIT)
    cfg = {"quartus": {"instr_mem_instances": [0, 3], "data_mem_instance": 2}}
    check_equal(mem_edit.rom_instances(LINK, cfg), [0, 3])
    check_equal(mem_edit.ram_instance(LINK, cfg), 2)
    cfg: dict[str, Any] = {
        "quartus": {"instr_mem_names": [], "instr_mem_instances": [1]}
    }
    check_equal(mem_edit.rom_instances(LINK, cfg), [1])
    check_equal(fake.calls, [])


def test_the_board_is_listed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A placa é listada uma vez."""
    fake = serve(monkeypatch, SPLIT)
    cfg = {"quartus": {"instr_mem_names": "INST", "data_mem_name": "DATA"}}
    for _ in range(3):
        mem_edit.rom_instances(LINK, cfg)
        mem_edit.ram_instance(LINK, cfg)
    check_equal(fake.calls, [("list_mems.tcl",)])


def test_programming_the_board_drops_the_listing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Programar a placa descarta a lista."""
    fake = serve(monkeypatch, SPLIT)
    cfg = {"quartus": {"data_mem_name": "DATA"}}
    mem_edit.ram_instance(LINK, cfg)
    with pytest.raises(FileNotFoundError):
        quartus_program.program_only("cable", tmp_path, "none.sof")
    mem_edit.ram_instance(LINK, cfg)
    check_equal(len(fake.calls), 2)


def test_target_from_config_uses_the_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O alvo da configuração usa o nome."""
    serve(monkeypatch, SPLIT)
    cfg = {"quartus": {"data_mem_name": "DATA", "data_mem_instance": 1}}
    check_equal(ram_target.target_from_config(cfg, LINK), 1)
    with pytest.raises(ValueError, match="link"):
        ram_target.target_from_config(cfg)


def test_sdram_backend_never_asks_the_board(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O backend de SDRAM nunca consulta a placa."""
    fake = serve(monkeypatch, SPLIT)
    cfg = {"quartus": {"data_backend": "sdram_debug", "data_mem_name": "DATA"}}
    check_equal(
        ram_target.target_from_config(cfg, LINK), ram_target.SdramDebugRam()
    )
    check_equal(fake.calls, [])
