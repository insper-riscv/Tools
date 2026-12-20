"""Política da checagem de fit: limiares, capacidades e V11 a V14.

Os limiares são constantes do Tools, sem opção para mudá-los ou para
forçar um resultado (decisão DM7 do plano Multi-FPGA). Um recurso acima
da capacidade é erro e um entre 85 % e 100 % é aviso. A mesma política
lê uma estimativa e um relatório do Quartus.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.quartus_reports import Quantity, ResourceUsage

# Limiares em frações exatas (num/den), sem ponto flutuante.
WARN_NUM, WARN_DEN = 85, 100
ERROR_NUM, ERROR_DEN = 100, 100
MAX_LOGIC_ERROR_PCT = 10.0
RESOURCE_LABELS = (
    "logic",
    "RAM bits",
    "RAM blocks",
    "multipliers",
    "PLLs",
    "pins",
)
UNIT_NAMES = {"alm": "ALM", "le": "LE"}


class Level(Enum):
    """Resultado da política para um recurso."""

    PASS = 0
    WARN = 1
    ERROR = 2


@dataclass(frozen=True)
class Finding:
    """Uma mensagem da checagem de fit.

    Parameters
    ----------
    code : str
        Regra do plano (``V11`` a ``V14`` e ``V18``).
    severity : str
        ``"E"`` ou ``"W"``.
    message : str
        Texto com o prefixo de severidade, como na seção 8 do plano.
    """

    code: str
    severity: str
    message: str


@dataclass(frozen=True)
class Capacity:
    """Capacidades do dispositivo, lidas de ``resources`` da placa.

    Parameters
    ----------
    logic_unit : str
        ``"alm"`` ou ``"le"``.
    logic : int
        Unidades lógicas do dispositivo.
    ram_blocks : int
        Blocos de RAM.
    bits_per_block : int
        Bits de um bloco de RAM.
    multipliers : int
        Multiplicadores na unidade que o Quartus conta.
    plls : int
        PLLs.
    user_pins : int or None
        Pinos de usuário do encapsulamento, None quando a placa não diz.
    """

    logic_unit: str
    logic: int
    ram_blocks: int
    bits_per_block: int
    multipliers: int
    plls: int
    user_pins: int | None

    @property
    def ram_bits(self) -> int:
        """Bits de memória em bloco do dispositivo."""
        return self.ram_blocks * self.bits_per_block


def capacity_from_resources(resources: Mapping[str, Any]) -> Capacity:
    """Monta as capacidades a partir do mapa ``resources`` de uma placa.

    Parameters
    ----------
    resources : mapping
        A seção ``resources`` de um ``board.yaml``.

    Returns
    -------
    Capacity
        As capacidades.

    Raises
    ------
    ValueError
        Quando falta um recurso ou ele não tem número.
    """
    try:
        logic = resources["logic"]
        ram = resources["block_ram"]
        return Capacity(
            logic_unit=str(logic["unit"]),
            logic=int(logic["total"]),
            ram_blocks=int(ram["blocks"]),
            bits_per_block=int(ram["bits_per_block"]),
            multipliers=int(resources["multipliers"]["total"]),
            plls=int(resources["plls"]),
            user_pins=(
                None
                if resources.get("user_pins") is None
                else int(resources["user_pins"])
            ),
        )
    except (KeyError, TypeError) as error:
        msg = f"incomplete resources: {error!r}"
        raise ValueError(msg) from error


def load_capacity(path: Path) -> Capacity:
    """Lê as capacidades de um ``board.yaml``.

    Parameters
    ----------
    path : Path
        O ``board.yaml``.

    Returns
    -------
    Capacity
        As capacidades da seção ``resources``.

    Raises
    ------
    ValueError
        Quando o arquivo não tem a seção ``resources`` ou ela está
        incompleta.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, Mapping):
        msg = f"{path}: not a mapping"
        raise ValueError(msg)
    resources = cast("Mapping[str, Any]", data).get("resources")
    if not isinstance(resources, Mapping):
        msg = f"{path}: no 'resources' section"
        raise ValueError(msg)
    return capacity_from_resources(cast("Mapping[str, Any]", resources))


def classify(used: int, total: int) -> Level:
    """Aplica a política: passa até 85 %, avisa até 100 %, senão erra.

    Parameters
    ----------
    used : int
        Quantidade usada ou estimada.
    total : int
        Capacidade.

    Returns
    -------
    Level
        PASS, WARN ou ERROR.
    """
    if used * ERROR_DEN > total * ERROR_NUM:
        return Level.ERROR
    if used * WARN_DEN > total * WARN_NUM:
        return Level.WARN
    return Level.PASS


def _fmt(value: int) -> str:
    """Escreve um inteiro com o separador de milhar."""
    return f"{value:,}"


def blocks_finding(
    blocks: int, capacity: Capacity, board: str
) -> Finding | None:
    """Checa os blocos de RAM estimados (V11).

    Parameters
    ----------
    blocks : int
        Blocos que o perfil precisa.
    capacity : Capacity
        Capacidades da placa.
    board : str
        Nome da placa, para a mensagem.

    Returns
    -------
    Finding or None
        Erro acima da capacidade, aviso acima de 85 %, senão None.
    """
    level = classify(blocks, capacity.ram_blocks)
    if level is Level.ERROR:
        util = blocks / max(capacity.ram_blocks, 1)
        return Finding(
            "V11",
            "E",
            f"E emulated memory needs {blocks} blocks above the "
            f"{capacity.ram_blocks} available on '{board}' "
            f"(utilization {util:.2f})",
        )
    if level is Level.WARN:
        pct = round(100 * blocks / capacity.ram_blocks)
        return Finding(
            "V11",
            "W",
            f"W emulated memory needs {blocks} blocks, {pct}% of the "
            f"{capacity.ram_blocks} available on '{board}'; "
            "only the fit decides",
        )
    return None


def logic_finding(
    estimate: int,
    capacity: Capacity,
    board: str,
    error_pct: float | None,
) -> Finding | None:
    """Checa a lógica estimada (V12 e V13).

    Parameters
    ----------
    estimate : int
        Lógica estimada na unidade da família.
    capacity : Capacity
        Capacidades da placa.
    board : str
        Nome da placa, para a mensagem.
    error_pct : float or None
        Erro esperado da família, para a mensagem.

    Returns
    -------
    Finding or None
        V12 acima da capacidade, V13 entre 85 % e 100 %, senão None.
    """
    unit = UNIT_NAMES.get(capacity.logic_unit, capacity.logic_unit)
    level = classify(estimate, capacity.logic)
    if level is Level.ERROR:
        util = estimate / max(capacity.logic, 1)
        expected = (
            "" if error_pct is None else f", expected error {error_pct:.0f}%"
        )
        return Finding(
            "V12",
            "E",
            f"E estimated logic {_fmt(estimate)} {unit} exceeds "
            f"{_fmt(capacity.logic)} {unit} on '{board}' "
            f"(utilization {util:.2f}{expected})",
        )
    if level is Level.WARN:
        pct = round(100 * estimate / capacity.logic)
        return Finding(
            "V13",
            "W",
            f"W estimated logic {_fmt(estimate)} {unit} is {pct}% of "
            f"{_fmt(capacity.logic)} {unit} on '{board}'; "
            "only the fit decides",
        )
    return None


def lut_findings(
    mlabs: int,
    available: int,
    logic: tuple[int, int],
    capacity: Capacity,
    board: str,
) -> list[Finding]:
    """Checa as memórias mantidas em lógica (V11 e V12).

    Parameters
    ----------
    mlabs : int
        Blocos MLAB que as memórias precisam.
    available : int
        Blocos MLAB da placa.
    logic : tuple of (int, int)
        Lógica das memórias e lógica estimada do restante (0 quando a
        família não tem calibração).
    capacity : Capacity
        Capacidades da placa.
    board : str
        Nome da placa, para a mensagem.

    Returns
    -------
    list of Finding
        O V11 dos blocos MLAB e o V12 da lógica. Vazia sem memórias em
        lógica ou quando elas cabem.
    """
    memories, rest = logic
    if not memories:
        return []
    found: list[Finding] = []
    if mlabs > available:
        found.append(
            Finding(
                "V11",
                "E",
                f"E memory in logic (storage: lut) needs {_fmt(mlabs)} MLAB "
                f"blocks above the {_fmt(available)} available on '{board}'",
            )
        )
    if memories + rest > capacity.logic:
        unit = UNIT_NAMES.get(capacity.logic_unit, capacity.logic_unit)
        found.append(
            Finding(
                "V12",
                "E",
                f"E memory in logic (storage: lut) needs {_fmt(memories)} "
                f"{unit}, {_fmt(memories + rest)} {unit} with the rest, above "
                f"the {_fmt(capacity.logic)} {unit} of '{board}'",
            )
        )
    return found


def uncalibrated_finding(
    family: str, reason: str | None = None, checked_memories: bool = False
) -> Finding:
    """Redige o V18: a família ou um coeficiente não tem medição.

    Parameters
    ----------
    family : str
        Identificador da família.
    reason : str, optional
        O que falta, quando é um coeficiente e não a tabela.
    checked_memories : bool, optional
        As memórias mantidas em lógica foram medidas e reportadas (V12).

    Returns
    -------
    Finding
        O aviso V18.
    """
    if reason is None and checked_memories:
        text = (
            f"W family '{family}' has no calibration; the logic estimate "
            "is skipped, only the memories kept in logic are checked"
        )
    elif reason is None:
        text = (
            f"W family '{family}' has no calibration; capacity estimate "
            "skipped, only the fit decides"
        )
    else:
        text = (
            f"W family '{family}' has no measurement for {reason}; the "
            "logic estimate is a lower bound and does not fail the check, "
            "only the fit decides"
        )
    return Finding("V18", "W", text)


def _exceeds(
    label: str, quantity: Quantity | None, total: int | None
) -> str | None:
    """Devolve ``label used/total`` se a quantidade passa do total."""
    if quantity is None:
        return None
    limit = quantity.total if quantity.total is not None else total
    if limit is None or quantity.used <= limit:
        return None
    return f"{label} {_fmt(quantity.used)}/{_fmt(limit)}"


def _limits(cap: Capacity | None) -> tuple[int | None, ...]:
    """Devolve o limite de cada recurso.

    São lógica, bits de RAM, blocos, multiplicadores, PLLs e pinos.
    """
    if cap is None:
        return (None,) * len(RESOURCE_LABELS)
    return (
        cap.logic,
        cap.ram_bits,
        cap.ram_blocks,
        cap.multipliers,
        cap.plls,
        cap.user_pins,
    )


def _quantities(usage: ResourceUsage) -> tuple[Quantity | None, ...]:
    """Devolve os seis recursos na ordem de RESOURCE_LABELS."""
    return (
        usage.logic,
        usage.ram_bits,
        usage.ram_blocks,
        usage.multipliers,
        usage.plls,
        usage.pins,
    )


def report_findings(
    usage: ResourceUsage, capacity: Capacity | None = None
) -> list[Finding]:
    """Compara um relatório do fitter com as capacidades (V14).

    Todos os recursos acima do limite são listados de uma vez, não só o
    primeiro. O limite é a capacidade que o relatório traz ou a de
    ``capacity`` quando o relatório não traz nenhuma (a síntese).

    Parameters
    ----------
    usage : ResourceUsage
        Recursos lidos do fitter.
    capacity : Capacity, optional
        Capacidades da placa, que completam as do relatório.

    Returns
    -------
    list of Finding
        Vazia, ou um erro V14 que nomeia todos os recursos acima do
        limite. A faixa de folga (85 % a 100 %) é um aviso por recurso.
    """
    unit = UNIT_NAMES.get(usage.logic_unit or "", "")
    labels = (f"logic {unit}".strip(), *RESOURCE_LABELS[1:])
    rows = list(
        zip(labels, _quantities(usage), _limits(capacity), strict=True)
    )
    names = [
        text
        for label, quantity, fallback in rows
        if (text := _exceeds(label, quantity, fallback))
    ]
    findings: list[Finding] = []
    if names:
        findings.append(
            Finding("V14", "E", "E fit report exceeds: " + "; ".join(names))
        )
    findings.extend(_tight(rows))
    return findings


def _tight(
    rows: Sequence[tuple[str, Quantity | None, int | None]],
) -> list[Finding]:
    """Avisa sobre os recursos entre 85 % e 100 % do limite."""
    out: list[Finding] = []
    for label, quantity, fallback in rows:
        if quantity is None:
            continue
        total = quantity.total if quantity.total is not None else fallback
        if total and classify(quantity.used, total) is Level.WARN:
            pct = round(100 * quantity.used / total)
            out.append(
                Finding(
                    "V14",
                    "W",
                    f"W fit report: {label} {_fmt(quantity.used)} is "
                    f"{pct}% of {_fmt(total)}; little slack",
                )
            )
    return out
