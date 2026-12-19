"""O decodificador contra o codificador de referência da especificação.

O fixture traz programas em C, C++ e Rust, o caminho que o Spike
executou em cada um e o trace que o codificador Python do repositório
`riscv-trace-spec` gravou (ver `fixtures/etrace/NOTICE`).
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from support import check, check_equal, check_false

from riscv_tools.etrace.data import DataDecoder, DataLayout
from riscv_tools.etrace.protocol import decode
from riscv_tools.trace_common.events import Lost, Retired, Trap
from riscv_tools.trace_common.program import Program
from riscv_tools.trace_common.settings import TraceSettings

_PATH = Path(__file__).parent / "fixtures/etrace/reference.json"
_DATA = cast("dict[str, Any]", json.loads(_PATH.read_text("utf-8")))
# Os tamanhos do `i_template.scf` do modelo de referência.
_OPTIONS = {"reference-support": "true", "context-width": "32"}


def _expected(name: str) -> list[int]:
    """Desfaz os trechos sequenciais do caminho executado."""
    pcs: list[int] = []
    for start, steps in _DATA["expected"][name]:
        pcs.append(start)
        for step in steps:
            pcs.append(pcs[-1] + 2 * int(step))
    return pcs


def _program(name: str) -> Program:
    """Monta o código de um programa do fixture."""
    return Program(
        [
            (start, bytes.fromhex(code))
            for start, code in _DATA["programs"][name]
        ]
    )


@pytest.mark.parametrize(
    "stream",
    _DATA["streams"],
    ids=lambda s: f"{s['program']}-full={s['full_address']}",
)
def test_path_matches_the_execution(stream: dict[str, Any]) -> None:
    """O caminho é o que o Spike executou."""
    name = stream["program"]
    data = bytes.fromhex(stream["trace"])
    # No modo de endereço inteiro o modelo de referência não desloca o
    # endereço, o que só é coerente com `iaddress_lsb_p` 0.
    options = {**_OPTIONS, "address-lsb": str(stream["address_lsb"])}
    events = list(decode(data, _program(name), TraceSettings(), options))
    check_false([e for e in events if isinstance(e, Lost)])
    check_equal(
        [e.pc for e in events if isinstance(e, Retired)], _expected(name)
    )
    if name == "c":
        traps = [e for e in events if isinstance(e, Trap)]
        check_equal({t.interrupt for t in traps}, {True, False})
        check(all(t.epc is not None for t in traps if not t.interrupt))


def _packets(data: bytes) -> Iterator[tuple[int, bytes]]:
    """Separa tipo e carga no formato do modelo de referência."""
    index = 0
    while index < len(data):
        length = data[index] & 0x1F
        kind = data[index] >> 5
        yield kind, data[index + 1 : index + 1 + length]
        index += 1 + length


@pytest.mark.parametrize(
    "record", _DATA["data"], ids=lambda r: f"full-address={r['full']}"
)
def test_data_accesses_match_the_execution(record: dict[str, Any]) -> None:
    """Os acessos são os do Spike."""
    decoder = DataDecoder(DataLayout(legacy=True))
    packets = list(_packets(bytes.fromhex(record["trace"])))
    # O primeiro e o último são pacotes de apoio, de instrução.
    kind = packets[1][0]
    found = [
        decoder.feed(int.from_bytes(payload, "little"), 8 * len(payload))
        for packet_kind, payload in packets
        if packet_kind == kind
    ]
    wanted = [
        ("store" if operation else "load", address, data, 1 << size)
        for operation, address, size, data in _DATA["accesses"]
    ]
    check_equal(
        [(a.operation, a.address, a.value, a.size) for a in found if a], wanted
    )
