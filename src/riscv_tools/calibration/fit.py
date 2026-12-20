"""Ajusta os coeficientes de uma família a partir das medidas cruas.

O modelo é linear nos coeficientes (seção 7.2 do plano), então o ajuste é
um mínimos quadrados comum sobre os perfis que não ficam de fora. Os
termos de cada perfil vêm de ``fit_estimate.terms``, a mesma função que o
estimador usa, e o erro é medido pela soma do próprio estimador, de modo
que a tabela e o estimador não divergem.
"""

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.calibration.profiles import (
    ProfileDef,
    ProfileList,
    spec_of,
)
from riscv_tools.fit_estimate import (
    DEFAULT_VOCABULARY,
    CalibrationTable,
    allowed_paths,
    estimate_logic,
    nest,
    terms,
)

CACHES = ("icache", "dcache")
EPSILON = 1e-9
PERCENT = 100.0


def load_records(directory: Path) -> dict[str, dict[str, Any]]:
    """Lê os registros crus de um diretório.

    Parameters
    ----------
    directory : Path
        ``boards/calibration/raw/<family>/``.

    Returns
    -------
    dict of {str: dict}
        Registro por id de perfil.
    """
    records: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.glob("*.yaml")):
        data = cast(
            "dict[str, Any]",
            yaml.safe_load(path.read_text(encoding="utf-8")),
        )
        records[str(data["id"])] = data
    return records


def _effective(
    values: Mapping[str, float], plan: ProfileList
) -> tuple[dict[str, float], float]:
    """Aplica os termos fixos e o vínculo da cache a uma linha.

    O tamanho de referência de uma cache já está no termo base, então o
    vínculo ``c0 = -reference * c1`` dobra a coluna de ``c0`` na de
    ``c1``.

    Retorna as colunas livres e a parte do valor que os termos fixos
    explicam.
    """
    free = dict(values)
    fixed_part = 0.0
    for path, coefficient in plan.fixed.items():
        fixed_part += coefficient * free.pop(path, 0.0)
    for cache in CACHES:
        c0 = free.pop(f"cache.{cache}.c0", 0.0)
        if f"cache.{cache}.c1" in free:
            free[f"cache.{cache}.c1"] -= plan.reference_kbit * c0
    return free, fixed_part


def _dot(left: Sequence[float], right: Sequence[float]) -> float:
    """Retorna o produto interno de dois vetores."""
    return sum(a * b for a, b in zip(left, right, strict=True))


def _orthogonalize(
    vector: list[float], basis: Sequence[tuple[str, list[float], list[float]]]
) -> tuple[list[float], list[float]]:
    """Tira de uma coluna os componentes dela na base já montada.

    Retorna o resto e os coeficientes das partes removidas.
    """
    coeffs = [0.0] * len(basis)
    for index, (_, unit, _) in enumerate(basis):
        coeffs[index] = _dot(unit, vector)
        vector = [
            v - coeffs[index] * u for v, u in zip(vector, unit, strict=True)
        ]
    return vector, coeffs


def _back_substitute(
    basis: Sequence[tuple[str, list[float], list[float]]],
    projections: Sequence[float],
) -> list[float]:
    """Resolve o sistema triangular superior do Gram-Schmidt."""
    solution = [0.0] * len(basis)
    for i in reversed(range(len(basis))):
        upper = sum(
            basis[j][2][i] * solution[j] for j in range(i + 1, len(basis))
        )
        solution[i] = (projections[i] - upper) / basis[i][2][i]
    return solution


def _least_squares(
    columns: Sequence[str],
    rows: Sequence[Mapping[str, float]],
    y: Sequence[float],
) -> tuple[dict[str, float], list[str]]:
    """Resolve por Gram-Schmidt modificado, sem as colunas dependentes.

    Retorna os coeficientes e as colunas que nenhuma combinação das
    anteriores separa.
    """
    basis: list[tuple[str, list[float], list[float]]] = []
    dependent: list[str] = []
    for name in columns:
        vector = [row.get(name, 0.0) for row in rows]
        scale = math.sqrt(_dot(vector, vector))
        vector, coeffs = _orthogonalize(vector, basis)
        norm = math.sqrt(_dot(vector, vector))
        if norm <= EPSILON * max(scale, 1.0):
            dependent.append(name)
            continue
        basis.append((name, [v / norm for v in vector], [*coeffs, norm]))
    projections = [_dot(unit, y) for _, unit, _ in basis]
    solution = _back_substitute(basis, projections)
    return {b[0]: solution[i] for i, b in enumerate(basis)}, dependent


def _rows(
    plan: ProfileList, records: Mapping[str, Mapping[str, Any]]
) -> list[tuple[ProfileDef, dict[str, float], float]]:
    """Junta cada perfil medido com os termos e a lógica dele."""
    out: list[tuple[ProfileDef, dict[str, float], float]] = []
    for definition in plan.profiles:
        record = records.get(definition.id)
        if record is None:
            continue
        logic = record["result"]["logic"]
        values = terms(spec_of(definition), plan.bits_per_block)
        out.append((definition, values, float(logic)))
    return out


def _coefficients(
    plan: ProfileList,
    fit_rows: Sequence[tuple[ProfileDef, dict[str, float], float]],
) -> tuple[dict[str, float | None], list[str]]:
    """Ajusta os termos livres e monta o esquema inteiro."""
    free_rows: list[dict[str, float]] = []
    targets: list[float] = []
    for _, values, logic in fit_rows:
        free, fixed_part = _effective(values, plan)
        free_rows.append(free)
        targets.append(logic - fixed_part)
    columns: list[str] = []
    for free in free_rows:
        columns.extend(k for k, v in free.items() if v and k not in columns)
    solved, dependent = _least_squares(columns, free_rows, targets)
    paths = allowed_paths(DEFAULT_VOCABULARY) or set()
    coefficients: dict[str, float | None] = dict.fromkeys(sorted(paths))
    coefficients.update({k: round(v, 3) for k, v in solved.items()})
    coefficients.update(plan.fixed)
    _tie_caches(coefficients, plan)
    return coefficients, dependent


def _tie_caches(
    coefficients: dict[str, float | None], plan: ProfileList
) -> None:
    """Calcula ``c0`` de cada cache do ``c1`` e da referência."""
    for cache in CACHES:
        c1 = coefficients.get(f"cache.{cache}.c1")
        if c1 is not None:
            coefficients[f"cache.{cache}.c0"] = round(
                -plan.reference_kbit * c1, 3
            )


def _errors(
    plan: ProfileList,
    table: CalibrationTable,
    rows: Sequence[tuple[ProfileDef, dict[str, float], float]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Mede o resíduo de cada perfil pela soma do estimador."""
    residuals: list[dict[str, Any]] = []
    for definition, _, logic in rows:
        predicted, missing = estimate_logic(
            spec_of(definition), table, plan.bits_per_block
        )
        residuals.append(
            {
                "id": definition.id,
                "holdout": definition.holdout,
                "outside": definition.outside,
                "measured": logic,
                "predicted": round(predicted, 1),
                "error_pct": round(100 * (predicted - logic) / logic, 3),
                "missing": list(missing),
            }
        )
    return residuals, _summary(residuals)


def _summary(residuals: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Resume os resíduos dos perfis dentro do domínio."""
    inside = [r for r in residuals if not r["outside"]]
    fit = [r["error_pct"] for r in inside if not r["holdout"]]
    held = [abs(r["error_pct"]) for r in inside if r["holdout"]]
    return {
        "rms_pct": round(math.sqrt(_dot(fit, fit) / len(fit)), 3),
        "max_fit_pct": round(max(abs(e) for e in fit), 3),
        "max_pct": round(max(held), 3) if held else None,
        "holdout": _ids(residuals, "holdout"),
        "outside": _ids(residuals, "outside"),
    }


def _ids(residuals: Sequence[dict[str, Any]], flag: str) -> list[str]:
    """Retorna os ids dos perfis que carregam a marca."""
    return [r["id"] for r in residuals if r[flag]]


def known_fit_check(
    plan: ProfileList,
    rows: Sequence[tuple[ProfileDef, dict[str, float], float]],
) -> dict[str, Any] | None:
    """Compara a estimativa de síntese com o fit conhecido do perfil.

    Returns
    -------
    dict or None
        A estimativa de síntese, a faixa de fit conhecida e a razão
        fit / síntese nas duas pontas, ou None sem perfil medido.
    """
    known = plan.known_fit
    for definition, _, logic in rows:
        if definition.id == known.get("profile"):
            low, high = (float(x) for x in known["alms"])
            return {
                "profile": definition.id,
                "map_estimate": logic,
                "known_fit_range": [low, high],
                "ratio_low": round(low / logic, 4),
                "ratio_high": round(high / logic, 4),
                "ratio_mid": round((low + high) / 2 / logic, 4),
            }
    return None


def fit_ratio_check(
    plan: ProfileList, records: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any] | None:
    """Mede a razão fitter / síntese nos registros que têm fit.

    Uma execução que para depois do fitter registra o que ele relatou ao
    lado da estimativa de síntese. A razão da família é a média de fit
    sobre síntese, e a dispersão é guardada para a tabela mostrar quanto
    um perfil se afasta dela.

    Returns
    -------
    dict or None
        ``profiles``, com a razão de cada um, ``ratio_low``,
        ``ratio_high`` e ``ratio_mid`` (a média), ou None quando nenhum
        registro tem fit.
    """
    ratios: dict[str, float] = {}
    for definition in plan.profiles:
        record = records.get(definition.id)
        if record is None or "fit_result" not in record:
            continue
        mapped = float(record["result"]["logic"])
        fitted = float(record["fit_result"]["logic"])
        ratios[definition.id] = round(fitted / mapped, 4)
    if not ratios:
        return None
    values = list(ratios.values())
    return {
        "profiles": ratios,
        "ratio_low": min(values),
        "ratio_high": max(values),
        "ratio_mid": round(sum(values) / len(values), 4),
    }


def fit_table(
    plan: ProfileList, records: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    """Ajusta uma família e monta o conteúdo do arquivo de calibração.

    Parameters
    ----------
    plan : ProfileList
        O plano da família.
    records : mapping
        Registros crus por id de perfil (veja load_records).

    Returns
    -------
    dict of {str: Any}
        A tabela de calibração no esquema da seção 7.2 do plano, com os
        resíduos de todos os perfis.

    Raises
    ------
    ValueError
        Quando nenhum perfil do plano tem registro.
    """
    rows = _rows(plan, records)
    fit_rows = [
        row for row in rows if not row[0].holdout and not row[0].outside
    ]
    if not fit_rows:
        msg = "no measured profile to fit"
        raise ValueError(msg)
    coefficients, dependent = _coefficients(plan, fit_rows)
    check = fit_ratio_check(plan, records) or known_fit_check(plan, rows)
    table = CalibrationTable(plan.family, plan.unit, coefficients)
    residuals, error = _errors(plan, table, rows)
    error["map_to_fit_ratio"] = check["ratio_mid"] if check else None
    result = _description(plan, records, fit_rows)
    result.update(
        {
            "unseparated": dependent,
            "coefficients": nest(coefficients),
            "error": error,
            "known_fit_check": check,
            "fmax": {"core_mhz_by_grade": {"C7": None}},
            "residuals": residuals,
        }
    )
    return result


def verify_table(
    plan: ProfileList,
    table: CalibrationTable,
    records: Mapping[str, Mapping[str, Any]],
    anchor: str,
) -> dict[str, Any]:
    """Compara uma tabela com perfis medidos em outro dispositivo.

    A tabela de uma família é o ajuste de um dispositivo e um topo. Um
    segundo dispositivo da mesma família (outro tamanho, outras memórias)
    desloca o termo do core pela parte do topo que difere, e os
    incrementos das extensões e caches ainda precisam valer. Por isso
    cada perfil é comparado duas vezes, com a tabela como está
    (``error_pct``) e com o termo do core deslocado pela diferença medida
    no perfil ``anchor`` (``anchored_error_pct``).

    Parameters
    ----------
    plan : ProfileList
        Os perfis medidos no segundo dispositivo.
    table : CalibrationTable
        A tabela da família, ajustada no primeiro dispositivo.
    records : mapping
        Registros crus do segundo dispositivo por id de perfil.
    anchor : str
        Id do perfil que fixa o deslocamento.

    Returns
    -------
    dict of {str: Any}
        O deslocamento, os resíduos e os erros das duas comparações.

    Raises
    ------
    ValueError
        Quando a âncora não tem registro.
    """
    rows = _rows(plan, records)
    predicted: dict[str, float] = {}
    for definition, _, _ in rows:
        value, _ = estimate_logic(
            spec_of(definition), table, plan.bits_per_block
        )
        predicted[definition.id] = value
    measured = {d.id: logic for d, _, logic in rows}
    if anchor not in measured:
        msg = f"the anchor profile '{anchor}' has no record"
        raise ValueError(msg)
    shift = measured[anchor] - predicted[anchor]
    residuals: list[dict[str, Any]] = []
    for definition, _, logic in rows:
        raw = predicted[definition.id]
        residuals.append(
            {
                "id": definition.id,
                "measured": logic,
                "predicted": round(raw, 1),
                "error_pct": round(PERCENT * (raw - logic) / logic, 3),
                "anchored_predicted": round(raw + shift, 1),
                "anchored_error_pct": round(
                    PERCENT * (raw + shift - logic) / logic, 3
                ),
            }
        )
    others = [r for r in residuals if r["id"] != anchor]
    if not others:
        msg = "only the anchor profile has a record; nothing to verify"
        raise ValueError(msg)
    return {
        "family": plan.family,
        "anchor": anchor,
        "shift": round(shift, 1),
        "profiles": len(residuals),
        "max_pct": max(abs(r["error_pct"]) for r in others),
        "anchored_max_pct": max(abs(r["anchored_error_pct"]) for r in others),
        "anchored_rms_pct": round(
            math.sqrt(
                sum(r["anchored_error_pct"] ** 2 for r in others) / len(others)
            ),
            3,
        ),
        "residuals": residuals,
    }


def _description(
    plan: ProfileList,
    records: Mapping[str, Mapping[str, Any]],
    fit_rows: Sequence[tuple[ProfileDef, dict[str, float], float]],
) -> dict[str, Any]:
    """Descreve de que o ajuste saiu (ferramenta, hashes, revisões)."""
    revs = {
        str(r.get("revisions", {}).get("Core"))
        for r in records.values()
        if r.get("revisions")
    }
    return {
        "family": plan.family,
        "unit": plan.unit,
        "tool": next(iter(records.values()))["tool"],
        "unit_basis": "quartus_map estimate",
        "fitted_on": [
            {
                "profile": d.id,
                "seed": plan.seed,
                "sources_hash": records[d.id]["sources_hash"],
            }
            for d, _, _ in fit_rows
        ],
        "core_revisions": sorted(revs),
        "reference_kbit": plan.reference_kbit,
        "absorbed": sorted(plan.fixed),
    }


def write_table(content: Mapping[str, Any], path: Path) -> None:
    """Escreve o arquivo de calibração.

    Parameters
    ----------
    content : mapping
        O que fit_table retornou.
    path : Path
        ``boards/calibration/<family>.yaml``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(dict(content), sort_keys=False), encoding="utf-8"
    )
