"""Atualiza o que decorre de uma mudança da plataforma.

O app muda o que a pessoa escolheu, e cabe ao Tools manter os endereços
e as seções que decorrem disso. Um campo que o próprio pedido escreveu
nunca é alterado.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from riscv_tools.app_api.bank_choice import (
    default_base,
    entry_address,
    generated_entries,
    has_banks,
)
from riscv_tools.app_api.yaml_doc import to_json, to_yaml
from riscv_tools.memory_map import evaluate
from riscv_tools.memory_map.banks import bank_step
from riscv_tools.new_project.layout import (
    Bank,
    instr_banks,
    reserved_bases,
    size_text,
)
from riscv_tools.new_project.platform_text import SDRAM, UART_SOURCES
from riscv_tools.new_project.target_data import Target

_CSR = ("zicsr", "zicntr", "zihpm")
_CHIPS = ("flash", SDRAM, "sram")


@dataclass
class Derivation:
    """O documento em mudança e o que foi derivado nele.

    Parameters
    ----------
    document : Any
        O documento, já com as mudanças do pedido.
    before : dict of {str: Any}
        O documento antes delas, como JSON.
    touched : tuple of tuple
        Os caminhos que o pedido escreveu.
    target : Target
        Os padrões do alvo.
    """

    document: Any
    before: dict[str, Any]
    touched: tuple[tuple[str | int, ...], ...]
    target: Target
    derived: list[list[str]] = field(default_factory=list[list[str]])

    def wrote(self, *path: str) -> bool:
        """Diz se o pedido escreveu em um caminho ou abaixo dele."""
        return any(done[: len(path)] == path for done in self.touched)

    @property
    def after(self) -> dict[str, Any]:
        """O documento como está agora, como JSON."""
        return cast("dict[str, Any]", to_json(self.document))

    def put(self, value: Any, *path: str) -> None:
        """Escreve um valor derivado e cria os mapeamentos no caminho."""
        node = self.document
        for key in path[:-1]:
            if key not in node:
                node[key] = to_yaml({})
            node = node[key]
        node[path[-1]] = to_yaml(value)
        self.derived.append(list(path))

    def drop(self, *path: str) -> None:
        """Remove uma seção derivada quando ela existe."""
        node: Any = self.document
        for key in path[:-1]:
            node = node.get(key)
            if node is None:
                return
        if path[-1] in node:
            del node[path[-1]]
            self.derived.append(list(path))


def _segment(document: dict[str, Any], side: str) -> dict[str, Any]:
    """Dá o primeiro segmento de um lado de `memory`, se houver.

    A primeira memória de instruções guarda a entrada do boot e os
    bancos, e a primeira memória de um lado guarda a cache dele.
    """
    memory: dict[str, Any] = document.get("memory") or {}
    listed: list[Any] = memory.get(side) or []
    first: Any = listed[0] if listed else {}
    return cast("dict[str, Any]", first) if isinstance(first, dict) else {}


def _range(document: dict[str, Any], side: str) -> tuple[int, int] | None:
    """Dá base e tamanho de um lado, ou None quando faltam.

    As memórias de dados formam uma só, da menor base ao maior fim, com
    as palavras do host no fim da memória mais alta. As instruções são a
    primeira memória, que guarda a entrada e os bancos.
    """
    segment = _segment(document, side)
    if side == "data":
        return _data_range(document)
    base = segment.get("base")
    if base is None:
        base = default_base(document)
    if base is None or "size" not in segment:
        return None
    return int(evaluate(base)), int(evaluate(segment["size"]))


def _data_range(document: dict[str, Any]) -> tuple[int, int] | None:
    """Dá base e tamanho das memórias de dados, ou None.

    Uma base omitida vem logo depois do fim da memória anterior.
    """
    memory: dict[str, Any] = document.get("memory") or {}
    listed: list[dict[str, Any]] = memory.get("data") or []
    if not listed or any("size" not in item for item in listed):
        return None
    spans: list[tuple[int, int]] = []
    end: int | None = None
    for item in listed:
        base = item.get("base", end)
        if base is None:
            return None
        start = int(evaluate(base))
        end = start + int(evaluate(item["size"]))
        spans.append((start, end))
    low = min(start for start, _ in spans)
    return low, max(stop for _, stop in spans) - low


def _moved(change: Derivation, side: str) -> tuple[int, int] | None:
    """Dá a nova faixa de um lado quando ela mudou."""
    new = _range(change.after, side)
    return None if new == _range(change.before, side) else new


def _reserved(change: Derivation) -> None:
    """Move as palavras do host com o fim da memória de dados."""
    new = _moved(change, "data")
    words: dict[str, Any] = change.after.get("reserved") or {}
    if new is None or change.wrote("reserved"):
        return
    for word, base in reserved_bases(*new).items():
        if word in words:
            change.put(f"0x{base:08X}", "reserved", word, "base")


def _flash(change: Derivation) -> None:
    """Move a entrada e os bancos com a memória de instruções."""
    moved = _moved(change, "instructions")
    document = change.after
    segment = _segment(document, "instructions")
    step = bank_step(segment)
    # Uma troca de tipo pede setores maiores sem mudar base nem tamanho.
    listed: Any = cast(
        "dict[str, Any]", document.get("instr_banks") or {}
    ).get("banks")
    stale = isinstance(listed, list) and any(
        int(evaluate(bank[key])) % step
        for bank in cast("list[dict[str, Any]]", listed)
        for key in ("base", "size")
    )
    new = moved or (_range(document, "instructions") if stale else None)
    if new is None:
        return
    base, size = new
    if moved and "boot" in document and not change.wrote("boot"):
        change.put(f"0x{base:08X}", "boot", "entry")
    if not has_banks(document) or change.wrote("instr_banks"):
        return
    _banks(change, instr_banks(base, size, step))


def _banks(change: Derivation, banks: tuple[Bank, ...]) -> None:
    """Move os bancos listados no lugar e mantém o layout deles."""
    listed: Any = change.document["instr_banks"]["banks"]
    wanted = {bank.name: bank for bank in banks}
    for entry in listed:
        bank = wanted.get(str(entry.get("name")))
        if bank is not None:
            entry["base"] = to_yaml(f"0x{bank.base:08X}")
            entry["size"] = to_yaml(size_text(bank.size))
    change.derived.append(["instr_banks", "banks"])


def _empty_flash(change: Derivation) -> None:
    """Remove uma seção `flash` que só nomeia uma região."""
    section: dict[str, Any] = change.after.get("instr_banks") or {}
    only_region = set(section) <= {"region", "banks"}
    if only_region and not change.wrote("instr_banks", "region"):
        change.drop("instr_banks")


def _bank_files(change: Derivation, banks: bool) -> None:
    """Acrescenta ou remove os arquivos dos bancos em `generate`."""
    if change.wrote("generate"):
        return
    if not banks:
        change.drop("generate", "bank_specs")
        change.drop("generate", "banks_h")
        return
    generate: dict[str, Any] = change.after.get("generate") or {}
    if "specs" not in generate:
        return
    section: Any = change.document["generate"]
    entries = generated_entries(generate["specs"])
    # Logo depois de `specs`, onde o `new-project` os escreve.
    for offset, (key, value) in enumerate(entries.items(), start=1):
        section.pop(key, None)
        section.insert(list(section).index("specs") + offset, key, value)
        change.derived.append(["generate", key])


def _bank_switch(change: Derivation) -> None:
    """Acompanha os bancos de instruções quando ligam ou desligam.

    Sem bancos, o boot salta para `boot.entry`, que é a base da memória
    de instruções. Com eles, o mesmo endereço é mantido.
    """
    banks = has_banks(change.after)
    if banks == has_banks(change.before):
        return
    if not banks:
        _empty_flash(change)
    boot: dict[str, Any] = change.after.get("boot") or {}
    if boot and not change.wrote("boot"):
        entry = entry_address(change.after)
        if boot.get("entry") != entry:
            change.put(entry, "boot", "entry")
    _bank_files(change, banks)


def _needs_mem_clock(document: dict[str, Any]) -> bool:
    """Diz se uma memória da plataforma usa o relógio `mem`.

    A memória de dados o usa na SDRAM, e um chip entre várias memórias
    de um lado também o usa.
    """
    memory: dict[str, Any] = document.get("memory") or {}
    listed: list[dict[str, Any]] = memory.get("instructions") or []
    chips = len(listed) > 1 and any(
        item.get("type") in (SDRAM, "flash") for item in listed
    )
    data: list[dict[str, Any]] = memory.get("data") or []
    if len(data) > 1:
        return chips or any(i.get("type") in (SDRAM, "sram") for i in data)
    return chips or _segment(document, "data").get("type") == SDRAM


def _mem_clock(change: Derivation) -> None:
    """Dá à SDRAM o relógio dela e o retira quando ela sai."""
    old = _needs_mem_clock(change.before)
    new = _needs_mem_clock(change.after)
    if old == new or change.wrote("clocks"):
        return
    clock = change.target.clocks.get("mem")
    if new:
        if clock is not None:
            change.put({"mhz": clock.mhz}, "clocks", "mem")
    elif not _uses_chip(change.after):
        change.drop("clocks", "mem")


def _uses_chip(document: dict[str, Any]) -> bool:
    """Diz se alguma memória está em um chip fora da FPGA."""
    memory: dict[str, Any] = document.get("memory") or {}
    return any(
        cast("dict[str, Any]", segment).get("type") in _CHIPS
        for side in ("instructions", "data")
        for segment in cast("list[Any]", memory.get(side) or [])
    )


def _extensions(document: dict[str, Any]) -> list[str]:
    """Lista as extensões do core."""
    core: dict[str, Any] = document.get("core") or {}
    listed: list[Any] = core.get("extensions") or []
    return [str(name) for name in listed]


def _peripherals(document: dict[str, Any]) -> dict[str, Any]:
    """Dá os `peripherals` de um documento."""
    return cast("dict[str, Any]", document.get("peripherals") or {})


def _takes_interrupts(document: dict[str, Any]) -> bool:
    """Diz se o core tem CSRs e existe um CLINT."""
    csr = any(name.lower() in _CSR for name in _extensions(document))
    return csr and "CLINT" in _peripherals(document)


def _with_interrupts(names: list[str], wanted: bool) -> list[str]:
    """Acrescenta ou remove as extensões de interrupção da lista."""
    if not wanted:
        return [n for n in names if n not in ("Interrupts", "Sscofpmf")]
    added = ["Interrupts", "AccessFaults"]
    if any(name.lower() == "zihpm" for name in names):
        added.append("Sscofpmf")
    return names + [name for name in added if name not in names]


def _core_interrupts(change: Derivation, wanted: bool) -> None:
    """Acrescenta ou remove as extensões de interrupção do core."""
    if change.wrote("core"):
        return
    names = _extensions(change.after)
    updated = _with_interrupts(names, wanted)
    if updated != names:
        change.put(updated, "core", "extensions")


def _sources(change: Derivation) -> list[dict[str, Any]]:
    """Lista as fontes do PLIC que os periféricos permitem."""
    document = change.after
    peripherals = _peripherals(document)
    section: dict[str, Any] = document.get("interrupts") or {}
    console = str(document.get("console", "jtag"))
    uart = {name for name, _ in UART_SOURCES.values()}
    kept = [
        item
        for item in cast("list[dict[str, Any]]", section.get("sources") or [])
        if item.get("name") not in uart
        and (item.get("name") != "FLASH" or "FLASH_CTRL" in peripherals)
    ]
    if "UART" not in peripherals or console not in UART_SOURCES:
        return kept
    name, number = UART_SOURCES[console]
    return [{"name": name, "id": number}, *kept]


def _interrupt_section(change: Derivation) -> None:
    """Mantém a seção `interrupts` como a plataforma permite."""
    document = change.after
    if change.wrote("interrupts"):
        return
    if "Interrupts" not in _extensions(document):
        change.drop("interrupts")
        return
    if "interrupts" not in document:
        change.put(change.target.mtime_hz, "interrupts", "mtime_hz")
    if "PLIC" not in _peripherals(document):
        change.drop("interrupts", "plic")
        change.drop("interrupts", "sources")
        return
    section: dict[str, Any] = document.get("interrupts") or {}
    if "plic" not in section:
        bits = change.target.plic_priority_bits
        change.put({"priority_bits": bits}, "interrupts", "plic")
    wanted = _sources(change)
    if wanted != section.get("sources", []):
        change.put(wanted, "interrupts", "sources")


def _interrupt_key(document: dict[str, Any]) -> tuple[Any, ...]:
    """Dá aquilo de que as interrupções de uma plataforma decorrem."""
    peripherals = _peripherals(document)
    return (
        _takes_interrupts(document),
        tuple(n in peripherals for n in ("PLIC", "UART", "FLASH_CTRL")),
        str(document.get("console", "jtag")),
    )


def _interrupts(change: Derivation) -> None:
    """Atualiza as interrupções quando a origem delas mudou."""
    old = _interrupt_key(change.before)
    new = _interrupt_key(change.after)
    if old == new:
        return
    if old[0] != new[0]:
        _core_interrupts(change, new[0])
    _interrupt_section(change)


def _has_video(document: dict[str, Any]) -> bool:
    """Diz se algum periférico aciona a saída de vídeo."""
    return any(
        isinstance(block, dict)
        and cast("dict[str, Any]", block).get("kind") == "video"
        for block in _peripherals(document).values()
    )


def _video(change: Derivation) -> None:
    """Mantém `io.video` enquanto há um periférico de vídeo."""
    old, new = _has_video(change.before), _has_video(change.after)
    if old == new or change.wrote("io"):
        return
    if new and "video" not in (change.after.get("io") or {}):
        change.put(change.target.video, "io", "video")
    elif not new:
        change.drop("io", "video")


_STEPS: tuple[Callable[[Derivation], None], ...] = (
    _reserved,
    _flash,
    _bank_switch,
    _mem_clock,
    _interrupts,
    _video,
)


def derive(change: Derivation) -> list[list[str]]:
    """Atualiza o que decorre das mudanças.

    Parameters
    ----------
    change : Derivation
        O documento alterado.

    Returns
    -------
    list of list of str
        Os caminhos que foram derivados.
    """
    for step in _STEPS:
        step(change)
    return change.derived
