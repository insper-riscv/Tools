"""Lê os resumos de recursos que o Quartus escreve.

Três arquivos trazem os recursos de uma compilação: o resumo da síntese
(``<revision>.map.summary``), o resumo do fitter
(``<revision>.fit.summary``) e as tabelas dos relatórios
(``<revision>.map.rpt``, ``<revision>.fit.rpt``). Os resumos são linhas
``Nome : valor``; os relatórios são tabelas com bordas. A síntese deixa
``N/A`` na linha de lógica do resumo, e a estimativa da lógica fica na
tabela de uso de recursos do ``map.rpt``.

O módulo lê os três tipos de arquivo de todas as famílias do projeto
(ALMs no Cyclone V; elementos lógicos no Cyclone IV E, no MAX 10 e no
Cyclone 10 LP). Ele só lê: as capacidades, os limites e a política são
de ``fit_estimate``.
"""

import re
from dataclasses import dataclass, field

LOGIC_LABELS = {
    "Logic utilization (in ALMs)": "alm",
    "Estimate of Logic utilization (ALMs needed)": "alm",
    "Logic utilization (ALMs needed / total ALMs on device)": "alm",
    "Total logic elements": "le",
}
RAM_BIT_LABELS = ("Total block memory bits", "Total memory bits")
RAM_BLOCK_LABELS = ("Total RAM Blocks",)
MULTIPLIER_LABELS = (
    "Total DSP Blocks",
    "Embedded Multiplier 9-bit elements",
)
PLL_LABELS = ("Total PLLs",)
PIN_LABELS = ("Total pins", "I/O pins")
REGISTER_LABELS = ("Total registers", "Dedicated logic registers")
META_LABELS = {
    "Fitter Status": "status",
    "Analysis & Synthesis Status": "status",
    "Quartus Prime Version": "version",
    "Revision Name": "revision",
    "Top-level Entity Name": "top_entity",
    "Family": "family",
    "Device": "device",
}
_NUMBER = re.compile(r"^\s*([\d,]+)\s*(?:/\s*([\d,]+))?")
_SUMMARY_LINE = re.compile(r"^(?P<key>[^:]+?)\s*:\s*(?P<value>.*)$")
_TABLE_ROW = re.compile(r"^;\s*(?P<label>[^;]*?)\s*;\s*(?P<usage>[^;]*?)\s*;")
_ENTITY_ROW = re.compile(
    r"^;(?P<indent> *)\|(?P<name>[^;|]+?)\|?\s*;\s*(?P<alut>\d+)"
    r"(?: \(\d+\))?\s*;\s*(?P<regs>\d+)(?: \(\d+\))?\s*;\s*"
    r"(?P<bits>\d+)\s*;"
)
_STATUS_WORD = re.compile(r"^(\w+)")
UNIT_STEP = 3
TABLE_BORDERS = 3


@dataclass(frozen=True)
class Quantity:
    """Um recurso como o Quartus o relata.

    Parameters
    ----------
    used : int
        Quantidade usada (ou estimada).
    total : int or None
        Capacidade do dispositivo, ``None`` quando o arquivo não a traz
        (a síntese não conhece os totais do fitter).
    """

    used: int
    total: int | None = None


@dataclass(frozen=True)
class Entity:
    """Uma linha da tabela de recursos por entidade do ``map.rpt``.

    Parameters
    ----------
    name : str
        Nome da instância na hierarquia.
    depth : int
        Profundidade na hierarquia (0 para o topo).
    luts : int
        ALUTs combinacionais, com as dos filhos.
    registers : int
        Registradores lógicos dedicados, com os dos filhos.
    memory_bits : int
        Bits de memória em bloco, com os dos filhos.
    """

    name: str
    depth: int
    luts: int
    registers: int
    memory_bits: int


@dataclass(frozen=True)
class RamUsage:
    """A memória em bloco de uma etapa da compilação.

    Parameters
    ----------
    bits : Quantity or None
        Bits de memória em bloco.
    blocks : Quantity or None
        Blocos de RAM (M10K, M9K).
    """

    bits: Quantity | None = None
    blocks: Quantity | None = None


@dataclass(frozen=True)
class DedicatedUsage:
    """Os blocos dedicados e pinos de uma etapa da compilação.

    Parameters
    ----------
    multipliers : Quantity or None
        Blocos DSP ou elementos de multiplicador embarcado.
    plls : Quantity or None
        PLLs.
    pins : Quantity or None
        Pinos.
    """

    multipliers: Quantity | None = None
    plls: Quantity | None = None
    pins: Quantity | None = None


@dataclass(frozen=True)
class ResourceUsage:
    """Os recursos de uma etapa da compilação, por tipo.

    As propriedades ``ram_bits``, ``ram_blocks``, ``multipliers``,
    ``plls`` e ``pins`` leem os grupos ``ram`` e ``dedicated``.

    Parameters
    ----------
    logic_unit : str or None
        ``"alm"`` ou ``"le"``, a unidade de ``logic``.
    logic : Quantity or None
        ALMs ou elementos lógicos.
    ram : RamUsage
        Bits e blocos de memória em bloco.
    dedicated : DedicatedUsage
        Blocos DSP, PLLs e pinos.
    registers : int or None
        Registradores lógicos dedicados.
    meta : dict of {str: str}
        ``status``, ``version``, ``revision``, ``top_entity``,
        ``family`` e ``device`` quando o arquivo os tem.
    entities : tuple of Entity
        Hierarquia do ``map.rpt`` (vazia nos outros arquivos).
    """

    logic_unit: str | None = None
    logic: Quantity | None = None
    ram: RamUsage = RamUsage()
    dedicated: DedicatedUsage = DedicatedUsage()
    registers: int | None = None
    meta: dict[str, str] = field(default_factory=dict[str, str])
    entities: tuple[Entity, ...] = ()

    @property
    def ram_bits(self) -> Quantity | None:
        """Dá os bits de memória em bloco."""
        return self.ram.bits

    @property
    def ram_blocks(self) -> Quantity | None:
        """Dá os blocos de RAM (M10K, M9K)."""
        return self.ram.blocks

    @property
    def multipliers(self) -> Quantity | None:
        """Dá os blocos DSP ou elementos de multiplicador embarcado."""
        return self.dedicated.multipliers

    @property
    def plls(self) -> Quantity | None:
        """Dá os PLLs."""
        return self.dedicated.plls

    @property
    def pins(self) -> Quantity | None:
        """Dá os pinos."""
        return self.dedicated.pins


def parse_quantity(text: str) -> Quantity | None:
    """Lê ``8,058 / 18,480 ( 44 % )`` ou ``4638``; ``N/A`` é None.

    Parameters
    ----------
    text : str
        Valor de uma linha de resumo ou célula de uma tabela.

    Returns
    -------
    Quantity or None
        A quantidade e a capacidade, quando há uma; None quando o texto
        não começa com um número.
    """
    found = _NUMBER.match(text)
    if found is None:
        return None
    used = int(found.group(1).replace(",", ""))
    total = found.group(2)
    return Quantity(used, int(total.replace(",", "")) if total else None)


def _pairs_of_summary(text: str) -> list[tuple[str, str]]:
    """Retorna os pares ``(name, value)`` de um arquivo de resumo."""
    pairs: list[tuple[str, str]] = []
    for line in text.splitlines():
        found = _SUMMARY_LINE.match(line.strip())
        if found:
            pairs.append((found.group("key"), found.group("value")))
    return pairs


def _pairs_of_table(text: str, title: str) -> list[tuple[str, str]]:
    """Retorna as linhas ``(label, usage)`` da tabela ``title``."""
    rows: list[tuple[str, str]] = []
    inside = False
    borders = 0
    for line in text.splitlines():
        if not inside:
            inside = line.startswith(f"; {title}")
            continue
        if line.startswith("+"):
            borders += 1
            # Bordas: depois do título, do cabeçalho e do fim da tabela.
            if borders == TABLE_BORDERS:
                break
            continue
        row = _usage_row(line)
        if row is not None:
            rows.append(row)
    return rows


def _usage_row(line: str) -> tuple[str, str] | None:
    """Retorna o ``(label, usage)`` de uma linha de tabela, ou None."""
    found = _TABLE_ROW.match(line)
    if found is None:
        return None
    label, usage = found.group("label"), found.group("usage")
    if label in ("Resource", "") or usage == "Usage":
        return None
    return label, usage


def _field_of(label: str) -> str | None:
    """Retorna o campo de ResourceUsage que o rótulo alimenta, se há."""
    for name, labels in (
        ("ram_bits", RAM_BIT_LABELS),
        ("ram_blocks", RAM_BLOCK_LABELS),
        ("multipliers", MULTIPLIER_LABELS),
        ("plls", PLL_LABELS),
        ("pins", PIN_LABELS),
    ):
        if label in labels:
            return name
    return None


def _usage_of_pairs(
    pairs: list[tuple[str, str]],
    entities: tuple[Entity, ...] = (),
) -> ResourceUsage:
    """Reúne os pares ``(label, value)`` em um ResourceUsage."""
    fields: dict[str, Quantity | None] = {}
    meta: dict[str, str] = {}
    unit: str | None = None
    registers: int | None = None
    for label, value in pairs:
        quantity = parse_quantity(value)
        if label in LOGIC_LABELS and quantity is not None:
            unit = LOGIC_LABELS[label]
            fields.setdefault("logic", quantity)
            continue
        name = _field_of(label)
        if name is not None and quantity:
            fields.setdefault(name, quantity)
        elif label in REGISTER_LABELS and quantity and registers is None:
            registers = quantity.used
        elif label in META_LABELS:
            meta.setdefault(META_LABELS[label], value.strip())
    return ResourceUsage(
        logic_unit=unit,
        logic=fields.get("logic"),
        ram=RamUsage(fields.get("ram_bits"), fields.get("ram_blocks")),
        dedicated=DedicatedUsage(
            fields.get("multipliers"),
            fields.get("plls"),
            fields.get("pins"),
        ),
        registers=registers,
        meta=meta,
        entities=entities,
    )


def parse_summary(text: str) -> ResourceUsage:
    """Lê um arquivo ``*.map.summary`` ou ``*.fit.summary``.

    Parameters
    ----------
    text : str
        Conteúdo do resumo.

    Returns
    -------
    ResourceUsage
        Os recursos do arquivo. No resumo da síntese, a lógica das
        famílias com ALM é ``N/A``, então ``logic`` é None.

    Raises
    ------
    ValueError
        Quando o texto não tem linha de identificação (status, versão,
        família etc.), nem de lógica, nem de pinos.
    """
    usage = _usage_of_pairs(_pairs_of_summary(text))
    if not usage.meta and usage.logic is None and usage.pins is None:
        msg = "no Quartus summary line found"
        raise ValueError(msg)
    return usage


def parse_entities(text: str, depth_limit: int = 2) -> tuple[Entity, ...]:
    """Lê a tabela de hierarquia do ``map.rpt`` até uma profundidade.

    Parameters
    ----------
    text : str
        Conteúdo do ``map.rpt``.
    depth_limit : int, optional
        Nível mais profundo mantido (0 é o topo); o padrão é 2.

    Returns
    -------
    tuple of Entity
        As linhas de "Analysis & Synthesis Resource Utilization by
        Entity" até ``depth_limit``, na ordem do arquivo.
    """
    rows: list[Entity] = []
    for line in text.splitlines():
        found = _ENTITY_ROW.match(line)
        if found is None:
            continue
        depth = (len(found.group("indent")) - 1) // UNIT_STEP
        if depth <= depth_limit:
            rows.append(
                Entity(
                    name=found.group("name").strip(),
                    depth=depth,
                    luts=int(found.group("alut")),
                    registers=int(found.group("regs")),
                    memory_bits=int(found.group("bits")),
                )
            )
    return tuple(rows)


def parse_map_report(
    report: str, summary: str | None = None, depth_limit: int = 2
) -> ResourceUsage:
    """Lê a síntese: a estimativa de lógica do ``map.rpt``.

    Parameters
    ----------
    report : str
        Conteúdo do ``<revision>.map.rpt``.
    summary : str, optional
        Conteúdo do ``<revision>.map.summary``; as linhas de status,
        versão e pinos dele completam as do relatório.
    depth_limit : int, optional
        Profundidade mantida da hierarquia; o padrão é 2.

    Returns
    -------
    ResourceUsage
        Os recursos depois da síntese, com a estimativa de lógica.

    Raises
    ------
    ValueError
        Quando o relatório não tem a tabela de uso de recursos.
    """
    pairs = _pairs_of_table(report, "Analysis & Synthesis Resource Usage")
    if not pairs:
        msg = "no 'Analysis & Synthesis Resource Usage Summary' table"
        raise ValueError(msg)
    head = _pairs_of_table(report, "Analysis & Synthesis Summary")
    summary_pairs = _pairs_of_summary(summary) if summary else []
    # O resumo vem primeiro: os PLLs e os pinos dele são os do projeto,
    # os da tabela contam também contadores internos do PLL.
    return _usage_of_pairs(
        summary_pairs + pairs + head,
        parse_entities(report, depth_limit),
    )


def parse_fit_report(report: str, summary: str | None = None) -> ResourceUsage:
    """Lê o fitter: capacidades e uso, do resumo ou do relatório dele.

    Parameters
    ----------
    report : str
        Conteúdo do ``<revision>.fit.rpt``; usado para o que o resumo
        não traz. Pode ser vazio.
    summary : str, optional
        Conteúdo do ``<revision>.fit.summary``, a fonte preferida.

    Returns
    -------
    ResourceUsage
        Os recursos depois do fit, cada um com a sua capacidade.

    Raises
    ------
    ValueError
        Quando os textos não têm linha de lógica nem de pinos.
    """
    pairs = _pairs_of_summary(summary) if summary else []
    pairs += _pairs_of_table(report or "", "Fitter Resource Usage Summary")
    usage = _usage_of_pairs(pairs)
    if usage.logic is None and usage.pins is None:
        msg = "no fitter resource line found"
        raise ValueError(msg)
    return usage


def succeeded(usage: ResourceUsage) -> bool:
    """Diz se a etapa terminou com ``Successful``.

    Parameters
    ----------
    usage : ResourceUsage
        Recursos lidos de um resumo.

    Returns
    -------
    bool
        True quando a linha de status começa com ``Successful``.
    """
    word = _STATUS_WORD.match(usage.meta.get("status", ""))
    return word is not None and word.group(1) == "Successful"
