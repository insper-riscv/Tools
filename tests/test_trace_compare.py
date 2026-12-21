"""Testes do trace_compare."""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from support import check, check_equal, check_in, check_is

from riscv_tools.cli.parser import main
from riscv_tools.trace_compare import (
    Masks,
    Retired,
    TraceFormatError,
    as_json,
    as_text,
    compare_traces,
    parse_csrs,
    parse_hw_trace,
    parse_range,
    parse_rvfi_trace,
    parse_spike_log,
)

# O que o Spike 1.1 imprime com `-l --log-commits` num programa pequeno.
SPIKE_LOG = """\
core   0: >>>>
core   0: 0x00000000 (0x000012b7) lui     t0, 0x1
core   0: 3 0x00000000 (0x000012b7) x5  0x00001000
core   0: 0x00000004 (0x02a00313) li      t1, 42
core   0: 3 0x00000004 (0x02a00313) x6  0x0000002a
core   0: 0x00000008 (0x0062a023) sw      t1, 0(t0)
core   0: 3 0x00000008 (0x0062a023) mem 0x00001000 0x0000002a
core   0: 0x0000000c (0x0002a383) lw      t2, 0(t0)
core   0: 3 0x0000000c (0x0002a383) x7  0x0000002a mem 0x00001000
core   0: 0x00000010 (0x007282a3) sb      t2, 5(t0)
core   0: 3 0x00000010 (0x007282a3) mem 0x00001005 0x2a
core   0: 0x00000014 (0x34002473) csrr    s0, mscratch
core   0: 3 0x00000014 (0x34002473) x8  0x00000000
core   0: 0x00000018 (0x34031073) csrw    mscratch, t1
core   0: 3 0x00000018 (0x34031073) c832_mscratch 0x0000002a
core   0: 3 0x0000001c (0x0000006f)
core   0: 3 0x0000001c (0x0000006f)
"""
SPIKE_PCS = [0x0, 0x4, 0x8, 0xC, 0x10, 0x14, 0x18, 0x1C, 0x1C]


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _hw_lines(spike_log: Path) -> list[dict[str, object]]:
    """Dá os registros do projeto que casam com o log do Spike."""
    out: list[dict[str, object]] = []
    for rec in parse_spike_log(spike_log):
        line: dict[str, object] = {"pc": rec.pc, "insn": rec.insn}
        if rec.rd is not None:
            line.update(rd=rec.rd, rd_value=rec.rd_value)
        if rec.mem is not None:
            line["mem"] = {
                "op": "w" if rec.mem.write else "r",
                "addr": rec.mem.address,
                "size": rec.mem.size,
                "value": rec.mem.value,
            }
        out.append(line)
    return out


def _hw(tmp_path: Path, lines: Sequence[Mapping[str, object]]) -> Path:
    return _write(
        tmp_path, "hw.jsonl", "\n".join(json.dumps(x) for x in lines)
    )


def test_spike_log_reads_registers_memory_and_sizes(tmp_path: Path) -> None:
    """Cada linha de commit dá pc, insn, rd, acesso e o tamanho."""
    records = parse_spike_log(_write(tmp_path, "s.log", SPIKE_LOG))
    check_equal([r.pc for r in records], SPIKE_PCS)
    check_equal((records[0].rd, records[0].rd_value), (5, 0x1000))
    store, load, byte_store = records[2].mem, records[3].mem, records[4].mem
    check(store is not None and store.write)
    check_equal(store.size if store else None, 4)
    check(load is not None and not load.write)
    check_equal(load.size if load else None, 4)
    check_equal(byte_store.size if byte_store else None, 1)
    check_equal(byte_store.value if byte_store else None, 0x2A)
    check_is(records[6].rd, None)


def test_equal_traces_agree_and_the_spin_tail_is_ignored(
    tmp_path: Path,
) -> None:
    """Projeto que para antes do laço de espera do Spike concorda."""
    log = _write(tmp_path, "s.log", SPIKE_LOG)
    lines = _hw_lines(log)[:8]
    result = compare_traces(
        parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    )
    check_is(result.divergence, None)
    check_equal(result.matched, 8)


@pytest.mark.parametrize(
    ("index", "change", "field"),
    [
        (1, {"rd_value": 0x2B}, "rd_value"),
        (1, {"rd": 7}, "rd"),
        (3, {"pc": 0x40}, "pc"),
        (4, {"insn": 0x13}, "insn"),
    ],
)
def test_first_divergence_names_the_field(
    tmp_path: Path, index: int, change: dict[str, int], field: str
) -> None:
    """A comparação para na primeira diferença e a nomeia."""
    log = _write(tmp_path, "s.log", SPIKE_LOG)
    lines = _hw_lines(log)
    lines[index].update(change)
    result = compare_traces(
        parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    )
    div = result.divergence
    check(div is not None)
    check_equal((div.index, div.field) if div else None, (index, field))
    check_in(f"field {field}", as_text(result))


def test_store_value_and_load_address_are_compared(tmp_path: Path) -> None:
    """Valor escrito errado e endereço de carga errado divergem."""
    log = _write(tmp_path, "s.log", SPIKE_LOG)
    spike = parse_spike_log(log)
    lines = _hw_lines(log)
    lines[2]["mem"] = {"op": "w", "addr": 0x1000, "size": 4, "value": 7}
    first = compare_traces(spike, parse_hw_trace(_hw(tmp_path, lines)))
    check_equal(
        first.divergence.field if first.divergence else "", "mem_value"
    )
    lines = _hw_lines(log)
    lines[3]["mem"] = {"op": "r", "addr": 0x1004, "size": 4}
    second = compare_traces(spike, parse_hw_trace(_hw(tmp_path, lines)))
    check_equal(second.divergence.field if second.divergence else "", "mem")


def test_a_design_that_stops_early_is_a_length_divergence(
    tmp_path: Path,
) -> None:
    """Registros que faltam antes do fim do programa divergem."""
    log = _write(tmp_path, "s.log", SPIKE_LOG)
    lines = _hw_lines(log)[:4]
    result = compare_traces(
        parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    )
    check_equal(result.divergence.field if result.divergence else "", "length")


def test_extra_records_fail_only_in_strict_length(tmp_path: Path) -> None:
    """Registros após a referência contam, ou falham no modo estrito."""
    log = _write(tmp_path, "s.log", SPIKE_LOG)
    spike = parse_spike_log(log)
    lines = _hw_lines(log) + [{"pc": 0x1C, "insn": 0x6F}] * 3
    hw = parse_hw_trace(_hw(tmp_path, lines))
    lax = compare_traces(spike, hw)
    check_is(lax.divergence, None)
    check_equal(lax.hw_extra, 3)
    strict = compare_traces(spike, hw, strict_length=True)
    check_equal(strict.divergence.field if strict.divergence else "", "length")


def test_masked_csr_read_and_what_depends_on_it(tmp_path: Path) -> None:
    """Leitura de CSR mascarada conta, e os dependentes não entram."""
    log = _write(
        tmp_path,
        "s.log",
        "core   0: 3 0x00000000 (0xc0102573) x10 0x00000064\n"
        "core   0: 3 0x00000004 (0x00150593) x11 0x00000065\n"
        "core   0: 3 0x00000008 (0x00b02023) mem 0x00000000 0x00000065\n"
        "core   0: 3 0x0000000c (0x00000593) x11 0x00000000\n",
    )
    lines = [
        {"pc": 0, "insn": 0xC0102573, "rd": 10, "rd_value": 0x90},
        {"pc": 4, "insn": 0x00150593, "rd": 11, "rd_value": 0x91},
        {
            "pc": 8,
            "insn": 0x00B02023,
            "mem": {"op": "w", "addr": 0, "size": 4, "value": 0x91},
        },
        {"pc": 12, "insn": 0x00000593, "rd": 11, "rd_value": 0},
    ]
    spike, hw = parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    plain = compare_traces(spike, hw)
    check_equal(plain.divergence.field if plain.divergence else "", "rd_value")
    masked = compare_traces(spike, hw, Masks(csrs=parse_csrs("time")))
    check_is(masked.divergence, None)
    check_equal(masked.masked, {"csr": 1, "derived": 2})


def test_branch_on_a_masked_value_explains_the_pc_divergence(
    tmp_path: Path,
) -> None:
    """Fluxo de controle que depende de valor mascarado avisa."""
    log = _write(
        tmp_path,
        "s.log",
        "core   0: 3 0x00000000 (0xc0102573) x10 0x00000001\n"
        "core   0: 3 0x00000004 (0x00050463)\n"
        "core   0: 3 0x0000000c (0x00000013)\n",
    )
    lines = [
        {"pc": 0, "insn": 0xC0102573, "rd": 10, "rd_value": 0},
        {"pc": 4, "insn": 0x00050463},
        {"pc": 8, "insn": 0x00000013},
    ]
    result = compare_traces(
        parse_spike_log(log),
        parse_hw_trace(_hw(tmp_path, lines)),
        Masks(csrs=parse_csrs("0xc01")),
    )
    div = result.divergence
    check_equal(div.field if div else "", "pc")
    check_in("masked x10", div.note if div else "")


def test_masked_mmio_load_is_counted(tmp_path: Path) -> None:
    """Uma carga de uma faixa mascarada não é comparada."""
    log = _write(
        tmp_path,
        "s.log",
        "core   0: 3 0x00000000 (0x0002a503) x10 0x00000000 mem 0x10000004\n",
    )
    lines = [
        {
            "pc": 0,
            "insn": 0x0002A503,
            "rd": 10,
            "rd_value": 5,
            "mem": {"op": "r", "addr": 0x10000004, "size": 4},
        }
    ]
    spike, hw = parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    check(compare_traces(spike, hw).divergence is not None)
    masks = Masks(mmio=(parse_range("0x10000000:0x1000"),))
    result = compare_traces(spike, hw, masks)
    check_is(result.divergence, None)
    check_equal(result.masked, {"mmio": 1})


def test_interrupt_handler_is_skipped_up_to_mret(tmp_path: Path) -> None:
    """Com a máscara, os registros de `intr` a `mret` ficam de fora."""
    log = _write(
        tmp_path,
        "s.log",
        "core   0: 3 0x00000000 (0x00000013)\n"
        "core   0: 3 0x00000004 (0x00000013)\n",
    )
    lines = [
        {"pc": 0, "insn": 0x13},
        {"pc": 0x100, "insn": 0x13, "event": "intr"},
        {"pc": 0x104, "insn": 0x13},
        {"pc": 0x108, "insn": 0x30200073},
        {"pc": 4, "insn": 0x13},
    ]
    spike, hw = parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    check(compare_traces(spike, hw).divergence is not None)
    result = compare_traces(spike, hw, Masks(interrupts=True))
    check_is(result.divergence, None)
    check_equal(result.masked, {"interrupt": 3})


def test_hw_trace_rejects_a_malformed_line(tmp_path: Path) -> None:
    """Linha sem `pc` e `insn` é um erro que a identifica."""
    with pytest.raises(TraceFormatError, match="line 2"):
        parse_hw_trace(_write(tmp_path, "h", '{"pc": 0, "insn": 1}\n{"x": 1}'))


def test_json_report_carries_the_divergence(tmp_path: Path) -> None:
    """O relatório JSON tem o campo, o índice e os dois registros."""
    log = _write(tmp_path, "s.log", SPIKE_LOG)
    lines = _hw_lines(log)
    lines[1]["rd_value"] = 1
    result = compare_traces(
        parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    )
    body = json.loads(as_json(result))
    check_equal(body["agree"], False)
    check_equal(body["divergence"]["field"], "rd_value")
    check_equal(body["divergence"]["hw"]["rd_value"], 1)


def _run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *extra: str) -> int:
    monkeypatch.setattr(
        "sys.argv",
        [
            "riscv-tools",
            "trace-compare",
            "--spike-log",
            str(tmp_path / "s.log"),
            "--hw-trace",
            str(tmp_path / "hw.jsonl"),
            *extra,
        ],
    )
    with pytest.raises(SystemExit) as stop:
        main()
    return int(str(stop.value.code))


def test_cli_exit_status(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Sai com 0 se concordam, 1 se divergem, 2 em entrada ruim."""
    log = _write(tmp_path, "s.log", SPIKE_LOG)
    lines = _hw_lines(log)
    _hw(tmp_path, lines)
    check_equal(_run(monkeypatch, tmp_path), 0)
    lines[1]["rd_value"] = 1
    _hw(tmp_path, lines)
    check_equal(_run(monkeypatch, tmp_path), 1)
    check_in("first divergence", capsys.readouterr().out)
    check_equal(_run(monkeypatch, tmp_path, "--mask-csr", "nope"), 2)


def test_trapped_instruction_of_the_design_is_skipped(tmp_path: Path) -> None:
    """O Spike não registra um trap, então o registro é pulado."""
    log = _write(
        tmp_path,
        "s.log",
        "core   0: 3 0x00000000 (0x00000013)\n"
        "core   0: 3 0x00000100 (0x00000013)\n",
    )
    lines = [
        {"pc": 0, "insn": 0x13},
        {"pc": 4, "insn": 0x73, "event": "trap"},
        {"pc": 0x100, "insn": 0x13},
    ]
    result = compare_traces(
        parse_spike_log(log), parse_hw_trace(_hw(tmp_path, lines))
    )
    check_is(result.divergence, None)
    check_equal(result.masked, {"trap": 1})


def _rvfi(**fields: int) -> str:
    """Escreve uma linha do arquivo do testbench do Core."""
    widths = [
        ("order", 16),
        ("valid", 1),
        ("insn", 8),
        ("trap", 1),
        ("halt", 1),
        ("intr", 1),
        ("mode", 1),
        ("ixl", 1),
        ("rs1_addr", 2),
        ("rs2_addr", 2),
        ("rs1_rdata", 8),
        ("rs2_rdata", 8),
        ("rd_addr", 2),
        ("rd_wdata", 8),
        ("pc_rdata", 8),
        ("pc_wdata", 8),
        ("mem_addr", 8),
        ("mem_rmask", 1),
        ("mem_wmask", 1),
        ("mem_rdata", 8),
        ("mem_wdata", 8),
    ]
    return " ".join(
        f"{fields.get(name, 0):0{width}x}" for name, width in widths
    )


def test_rvfi_file_gives_register_access_and_events(
    tmp_path: Path,
) -> None:
    """A máscara de bytes dá o tamanho e o valor deslocado."""
    text = "\n".join(
        [
            _rvfi(
                valid=1,
                insn=0x500093,
                mode=3,
                ixl=1,
                rd_addr=1,
                rd_wdata=5,
                pc_wdata=4,
            ),
            _rvfi(
                valid=1,
                insn=0x00A00023,
                mem_addr=0x1001,
                mem_wmask=0b0010,
                mem_wdata=0x2A00,
                pc_rdata=4,
            ),
            _rvfi(
                valid=1,
                insn=0x00100503,
                rd_addr=10,
                rd_wdata=0x2A,
                mem_addr=0x1001,
                mem_rmask=0b0010,
                mem_rdata=0x2A00,
                pc_rdata=8,
            ),
            _rvfi(trap=1, insn=0x00000073, pc_rdata=12),
            _rvfi(valid=1, intr=1, insn=0x13, pc_rdata=0x100),
        ]
    )
    records = parse_rvfi_trace(_write(tmp_path, "rvfi.txt", text))
    check_equal([r.event for r in records], ["", "", "", "trap", "intr"])
    check_equal((records[0].rd, records[0].rd_value), (1, 5))
    store, load = records[1].mem, records[2].mem
    check_equal(
        (store.write, store.size, store.address, store.value)
        if store
        else None,
        (True, 1, 0x1001, 0x2A),
    )
    check_equal(
        (load.write, load.size, load.value) if load else None,
        (False, 1, None),
    )
    check_is(records[3].mem, None)
    check_equal(records[3].pc, 12)


def test_rvfi_file_with_a_bad_line_names_the_line(tmp_path: Path) -> None:
    """Uma linha sem as 21 colunas hexadecimais é um erro."""
    short = _write(tmp_path, "a.txt", _rvfi(valid=1) + "\n0 1 2")
    with pytest.raises(TraceFormatError, match="line 2"):
        parse_rvfi_trace(short)
    bad = _write(tmp_path, "b.txt", _rvfi(valid=1).replace("0", "z", 1))
    with pytest.raises(TraceFormatError, match="line 1"):
        parse_rvfi_trace(bad)


def _rvfi_row(rec: Retired) -> str:
    """Escreve a linha do arquivo do Core de um registro do Spike."""
    mem = rec.mem
    mask = 0 if mem is None else ((1 << mem.size) - 1)
    write = mem is not None and mem.write
    return _rvfi(
        valid=1,
        insn=rec.insn,
        rd_addr=rec.rd or 0,
        rd_wdata=rec.rd_value or 0,
        pc_rdata=rec.pc,
        mem_addr=mem.address if mem else 0,
        mem_wmask=mask if write else 0,
        mem_rmask=0 if write else mask,
        mem_wdata=(mem.value or 0) if mem and write else 0,
    )


def test_cli_reads_the_rvfi_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`--hw-format rvfi` compara o arquivo do Core ao log do Spike."""
    _write(tmp_path, "s.log", SPIKE_LOG)
    spike = parse_spike_log(tmp_path / "s.log")
    rows = [_rvfi_row(rec) for rec in spike]
    _write(tmp_path, "hw.jsonl", "\n".join(rows))
    check_equal(_run(monkeypatch, tmp_path, "--hw-format", "rvfi"), 0)
