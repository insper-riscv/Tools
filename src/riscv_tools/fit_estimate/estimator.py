"""Estimativa rápida do fit de um perfil, sem o Quartus.

A estimativa soma o custo de cada bloco do perfil com os coeficientes da
tabela de calibração da família (seção 7.2 do plano). O mapeamento do
perfil para os termos é uma única função, ``terms``, que a calibração
também usa para ajustar os coeficientes. Assim o ajuste e a estimativa
não podem discordar sobre o que um termo significa.
"""

import math
from dataclasses import dataclass, field

from riscv_tools.fit_estimate.lut_cost import lut_check
from riscv_tools.fit_estimate.policy import (
    Capacity,
    Finding,
    blocks_finding,
    logic_finding,
    uncalibrated_finding,
)
from riscv_tools.fit_estimate.table import CalibrationTable
from riscv_tools.memory_map.storage import LutMemory

BITS_PER_KBIT = 1024
CSR_EXTENSIONS = ("Zicsr", "Zicntr", "Zihpm")
FLAG_EXTENSIONS = ("Zicclsm", "Zifencei", "Zimop", "Zicond")
FLAG_EXTRAS = ("Zihintntl", "Zihintpause", "Interrupts")


@dataclass(frozen=True)
class IsaSpec:
    """A ISA de um perfil.

    Parameters
    ----------
    base : str
        ``"rv32i"``, ``"rv32e"``, ``"rv64i"`` ou ``"rv64e"``.
    extensions : frozenset of str
        Extensões do perfil, com os nomes da matriz do Core.
    extras : frozenset of str
        ``extras`` da plataforma.
    """

    base: str = "rv32i"
    extensions: frozenset[str] = frozenset()
    extras: frozenset[str] = frozenset()


@dataclass(frozen=True)
class HpmSpec:
    """O tamanho do Zihpm de um perfil.

    Parameters
    ----------
    counters : int
        Contadores do Zihpm (0 a 29).
    width : int
        Bits de cada contador.
    """

    counters: int = 0
    width: int = 0


@dataclass(frozen=True)
class CacheSpec:
    """As caches de um perfil.

    Parameters
    ----------
    icache_kbit : float or None
        Cache de instruções em kbit, None sem ela.
    dcache_kbit : float or None
        Cache de dados em kbit, None sem ela.
    """

    icache_kbit: float | None = None
    dcache_kbit: float | None = None


@dataclass(frozen=True)
class MemorySpec:
    """As memórias de um perfil que ocupam blocos de RAM ou lógica.

    Parameters
    ----------
    emulated_bytes : tuple of int
        Bytes de cada memória emulada.
    register_blocks : int
        Blocos de RAM usados por bancos de registradores e buffers.
    word_bytes : tuple of int
        Bytes de cada memória de palavras de 32 bits em blocos, que usa
        só uma potência de dois dos bits de um bloco.
    lut_memories : tuple of LutMemory
        Memórias mantidas em lógica.
    """

    emulated_bytes: tuple[int, ...] = ()
    register_blocks: int = 0
    word_bytes: tuple[int, ...] = ()
    lut_memories: tuple[LutMemory, ...] = ()


@dataclass(frozen=True)
class ProfileSpec:
    """O que a estimativa precisa saber sobre um perfil.

    Parameters
    ----------
    isa : IsaSpec
        A base, as extensões e os extras.
    hpm : HpmSpec
        Os contadores do Zihpm.
    caches : CacheSpec
        As caches de instruções e de dados.
    peripherals : frozenset of str
        Periféricos contados pela tabela (os que ela separa).
    backends : tuple of str
        Controladores de dispositivo (``sdram_16``, ``nor``, ...).
    memories : MemorySpec
        As memórias emuladas, os blocos de registradores e as memórias
        mantidas em lógica.
    """

    isa: IsaSpec = IsaSpec()
    hpm: HpmSpec = HpmSpec()
    caches: CacheSpec = CacheSpec()
    peripherals: frozenset[str] = frozenset()
    backends: tuple[str, ...] = ()
    memories: MemorySpec = MemorySpec()


@dataclass(frozen=True)
class Estimate:
    """Resultado da estimativa de um perfil em uma placa.

    Parameters
    ----------
    logic : float or None
        Lógica estimada na unidade da família, já multiplicada pela
        razão entre fit e síntese. None sem calibração.
    blocks : int
        Blocos de RAM que o perfil precisa.
    findings : list of Finding
        V11, V12, V13 e V18.
    missing : tuple of str
        Termos do perfil cujo coeficiente é nulo.
    """

    logic: float | None
    blocks: int
    findings: list[Finding] = field(default_factory=list[Finding])
    missing: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """Diz se nenhum achado é erro."""
        return all(finding.severity != "E" for finding in self.findings)


def _has(spec: ProfileSpec, name: str) -> bool:
    """Diz se uma extensão está ligada, seja qual for a lista."""
    return name in spec.isa.extensions or name in spec.isa.extras


def _memory_blocks(spec: ProfileSpec, bits_per_block: int) -> int:
    """Conta os blocos das memórias de um perfil.

    Uma memória de palavras de 32 bits usa 8 de cada 10 bits de um bloco
    M10K (8 de cada 9 de um M9K), como o Quartus informa para
    ``block_ram``.
    """
    word_bits = 1 << (bits_per_block.bit_length() - 1)
    return sum(
        math.ceil(8 * size / bits_per_block)
        for size in spec.memories.emulated_bytes
    ) + sum(
        math.ceil(8 * size / word_bits) for size in spec.memories.word_bytes
    )


def terms(
    spec: ProfileSpec, bits_per_block: int | None = None
) -> dict[str, float]:
    """Mapeia um perfil para o valor de cada termo do modelo.

    As implicações da ISA são aplicadas aqui. Zicntr e Zihpm implicam
    Zicsr, M implica Zmmul e Sscofpmf precisa do Zihpm e das
    interrupções. Um termo ausente do resultado vale zero.

    Parameters
    ----------
    spec : ProfileSpec
        O perfil.
    bits_per_block : int, optional
        Bits de um bloco de RAM. Com ele, o termo da cola das memórias
        emuladas conta os blocos delas.

    Returns
    -------
    dict of {str: float}
        Caminho do coeficiente para o valor que ele multiplica.
    """
    out: dict[str, float] = {f"core.{spec.isa.base}": 1.0}
    out.update(_isa_terms(spec))
    out.update(
        {f"extensions.{n}": 1.0 for n in FLAG_EXTENSIONS if _has(spec, n)}
    )
    out.update({f"extras.{n}": 1.0 for n in FLAG_EXTRAS if _has(spec, n)})
    out.update(_hpm_terms(spec))
    out.update(_cache_terms(spec))
    out.update({f"peripherals.{name}": 1.0 for name in spec.peripherals})
    out.update({f"backends.{name}": 1.0 for name in spec.backends})
    if bits_per_block and (
        spec.memories.emulated_bytes or spec.memories.word_bytes
    ):
        out["per_block_glue"] = float(_memory_blocks(spec, bits_per_block))
    return out


def _cache_terms(spec: ProfileSpec) -> dict[str, float]:
    """Devolve os dois termos de cada cache que o perfil tem."""
    out: dict[str, float] = {}
    for cache, kbit in (
        ("icache", spec.caches.icache_kbit),
        ("dcache", spec.caches.dcache_kbit),
    ):
        if kbit is not None:
            out[f"cache.{cache}.c0"] = 1.0
            out[f"cache.{cache}.c1"] = float(kbit)
    return out


def _isa_terms(spec: ProfileSpec) -> dict[str, float]:
    """Devolve os termos de Zicsr, Zicntr, Zmmul e M."""
    out: dict[str, float] = {}
    isa_m = "M" in spec.isa.extensions
    if any(name in spec.isa.extensions for name in CSR_EXTENSIONS):
        out["extensions.Zicsr"] = 1.0
    if "Zicntr" in spec.isa.extensions:
        out["extensions.Zicntr"] = 1.0
    if isa_m or "Zmmul" in spec.isa.extensions:
        out["extensions.Zmmul"] = 1.0
    if isa_m:
        out["extensions.M"] = 1.0
    return out


def _hpm_terms(spec: ProfileSpec) -> dict[str, float]:
    """Devolve os termos dos contadores Zihpm e do Sscofpmf."""
    if "Zihpm" not in spec.isa.extensions:
        return {}
    count = float(spec.hpm.counters)
    out = {
        "zihpm.a0": 1.0,
        "zihpm.a1": count,
        "zihpm.a2": count * spec.hpm.width,
    }
    if _has(spec, "Sscofpmf") and _has(spec, "Interrupts"):
        out["extras.Sscofpmf"] = 1.0
    return out


def blocks_needed(spec: ProfileSpec, bits_per_block: int) -> int:
    """Conta os blocos de RAM de um perfil (seção 7.2 do plano).

    Parameters
    ----------
    spec : ProfileSpec
        O perfil.
    bits_per_block : int
        Bits de um bloco da família.

    Returns
    -------
    int
        Blocos das memórias emuladas, das caches e dos registradores.
    """
    memories = _memory_blocks(spec, bits_per_block)
    caches = sum(
        math.ceil(kbit * BITS_PER_KBIT / bits_per_block)
        for kbit in (spec.caches.icache_kbit, spec.caches.dcache_kbit)
        if kbit is not None
    )
    return memories + caches + spec.memories.register_blocks


def estimate_logic(
    spec: ProfileSpec, table: CalibrationTable, bits_per_block: int | None
) -> tuple[float, tuple[str, ...]]:
    """Soma os termos conhecidos da tabela.

    Parameters
    ----------
    spec : ProfileSpec
        O perfil.
    table : CalibrationTable
        Calibração da família.
    bits_per_block : int or None
        Bits de um bloco de RAM da família.

    Returns
    -------
    tuple
        A soma dos termos com coeficiente e os caminhos dos termos sem
        nenhum (nulo ou ausente da tabela).
    """
    total = 0.0
    missing: list[str] = []
    values = terms(spec, bits_per_block)
    for path, value in values.items():
        if value == 0.0:
            continue
        coefficient = table.coefficients.get(path)
        if coefficient is None:
            missing.append(path)
        else:
            total += coefficient * value
    return total, tuple(missing)


def estimate(
    spec: ProfileSpec,
    table: CalibrationTable,
    capacity: Capacity,
    board: str,
) -> Estimate:
    """Estima se um perfil cabe em uma placa (V11, V12, V13, V18).

    Não há opção para forçar um resultado, pois os limiares são
    constantes da política. A lógica só é erro quando a família está
    validada (erro máximo até 10 %). Até lá, a checagem dá V18 e o fit
    decide. Memórias mantidas em lógica que precisam de mais blocos MLAB
    ou de mais lógica do que a placa tem são sempre erro.

    Parameters
    ----------
    spec : ProfileSpec
        O perfil com os backends.
    table : CalibrationTable
        Calibração da família da placa.
    capacity : Capacity
        ``resources`` da placa.
    board : str
        Nome da placa, para as mensagens.

    Returns
    -------
    Estimate
        Os números e os achados.
    """
    blocks = blocks_needed(spec, capacity.bits_per_block)
    findings: list[Finding] = []
    block_issue = blocks_finding(blocks, capacity, board)
    if block_issue:
        findings.append(block_issue)
    total, missing = estimate_logic(spec, table, capacity.bits_per_block)
    known = any(v is not None for v in table.coefficients.values())
    core = total * (table.map_to_fit_ratio or 1.0) if known else 0.0
    # A lógica das memórias é medida no fit, então o que ela não deixa
    # caber é erro mesmo numa família sem tabela validada.
    in_logic, excess = lut_check(
        spec.memories.lut_memories, round(core), capacity, board
    )
    findings.extend(excess)
    if not known:
        findings.append(
            uncalibrated_finding(table.family, checked_memories=bool(excess))
        )
        return Estimate(None, blocks, findings, missing)
    logic = core + in_logic
    if missing:
        findings.append(uncalibrated_finding(table.family, ", ".join(missing)))
    if not table.logic_error_enabled:
        findings.append(
            uncalibrated_finding(
                table.family, "a validated error (maximum above 10 %)"
            )
        )
        return Estimate(logic, blocks, findings, missing)
    issue = logic_finding(
        round(logic), capacity, board, table.error.get("max_pct")
    )
    # O V12 das memórias em lógica já diz o que não cabe.
    if "V12" in [item.code for item in excess]:
        issue = None
    if issue and not (missing and issue.severity == "W"):
        findings.append(issue)
    return Estimate(logic, blocks, findings, missing)
