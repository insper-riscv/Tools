"""Roda as regras de provê e exige numa plataforma e nas placas dela.

As regras rodam no `check-memory-map`, em toda placa que a plataforma
nomeia. Uma plataforma que não nomeia placa (`board` ou `boards`) não é
conferida, de modo que as plataformas escritas antes do catálogo de
placas continuam passando.
"""

from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from riscv_tools.board_check.context import (
    BoardCatalog,
    Context,
    external_regions,
)
from riscv_tools.board_check.findings import Finding, error
from riscv_tools.board_check.rules_board import (
    rule_v16,
    rule_v18,
)
from riscv_tools.board_check.rules_buses import rule_buses
from riscv_tools.board_check.rules_clocks import rule_v7, rule_v8, rule_v15
from riscv_tools.board_check.rules_debug import rule_debug
from riscv_tools.board_check.rules_devices import (
    rule_v2,
    rule_v3,
    rule_v9,
    rule_v10,
    rule_v19,
)
from riscv_tools.board_check.rules_fit import capacity_report, rule_fit
from riscv_tools.board_check.rules_lut import rule_v29
from riscv_tools.board_check.rules_pins import rule_pins
from riscv_tools.board_check.rules_roles import rule_io, rule_v4
from riscv_tools.board_check.rules_video import rule_video
from riscv_tools.board_schema import (
    Board,
    Catalog,
    Chip,
    Family,
    NotFoundError,
    Pin,
    PlatformBoardFields,
    SchemaError,
    VideoMode,
    declares_board,
    parse_platform_fields,
)
from riscv_tools.board_schema.platform_fields import read_platform_file
from riscv_tools.fit_estimate.table import CalibrationTable, load_table
from riscv_tools.sources import SourcesError, closure_needs

RULES = (
    rule_v2,
    rule_v3,
    rule_v4,
    rule_io,
    rule_v7,
    rule_v8,
    rule_v9,
    rule_v10,
    rule_v15,
    rule_v16,
    rule_v18,
    rule_v19,
    rule_fit,
    rule_video,
    rule_buses,
    rule_v29,
    rule_pins,
    rule_debug,
)
KNOWN_SHOWN = 12


def _known(names: list[str]) -> str:
    """Escreve os nomes do catálogo para uma mensagem de não achado.

    Parameters
    ----------
    names : list of str
        Os nomes.

    Returns
    -------
    str
        Os primeiros nomes, com `...` quando há mais.
    """
    shown = ", ".join(names[:KNOWN_SHOWN])
    return shown + (", ..." if len(names) > KNOWN_SHOWN else "")


def _chips(
    catalog: Catalog, board_name: str, names: list[str]
) -> tuple[dict[str, Chip], list[Finding]]:
    """Lê os chips que uma placa carrega.

    Parameters
    ----------
    catalog : Catalog
        O catálogo.
    board_name : str
        A placa, para as mensagens.
    names : list of str
        Os chips que a placa nomeia.

    Returns
    -------
    tuple of (dict of str to Chip, list of Finding)
        Os chips lidos e um erro V1 por cada um que falhou.
    """
    chips: dict[str, Chip] = {}
    found: list[Finding] = []
    for name in names:
        try:
            chips[name] = catalog.load_chip(name)
        except NotFoundError as missing:
            found.append(
                error(
                    "V1",
                    f"chip '{name}' of board '{board_name}' not found in "
                    f"chips/ (known: {_known(missing.known)})",
                )
            )
        except SchemaError as bad:
            found.extend(
                error("V1", f"chip '{name}' is invalid: {problem}")
                for problem in bad.problems
            )
    return chips, found


def _pins(
    catalog: Catalog, board_name: str, board: Board
) -> tuple[list[Pin] | None, list[Finding]]:
    """Lê o arquivo de pinos de uma placa.

    Parameters
    ----------
    catalog : Catalog
        O catálogo.
    board_name : str
        A placa.
    board : Board
        A placa, que nomeia o arquivo de pinos dela.

    Returns
    -------
    tuple of (list of Pin or None, list of Finding)
        Os sinais, None quando o arquivo não se lê, e os erros V1.
    """
    try:
        return catalog.load_pins(board_name, board), []
    except SchemaError as bad:
        return None, [
            error("V1", f"pins of board '{board_name}': {problem}")
            for problem in bad.problems
        ]


def _calibrated(catalog: Catalog, family: Family) -> bool:
    """Diz se a família tem o arquivo de calibração.

    Parameters
    ----------
    catalog : Catalog
        O catálogo.
    family : Family
        A família.

    Returns
    -------
    bool
        Verdadeiro quando a família nomeia um arquivo de calibração que
        existe.
    """
    return bool(
        family.calibration and (catalog.boards / family.calibration).is_file()
    )


def _table(
    catalog: Catalog, family: Family
) -> tuple[CalibrationTable | None, list[Finding]]:
    """Lê a tabela de calibração da família.

    Parameters
    ----------
    catalog : Catalog
        O catálogo.
    family : Family
        A família.

    Returns
    -------
    tuple of (CalibrationTable or None, list of Finding)
        A tabela, None quando a família não nomeia arquivo, ele falta ou
        é inválido, e o erro V1 de um inválido.
    """
    if not _calibrated(catalog, family):
        return None, []
    path = catalog.boards / str(family.calibration)
    try:
        return load_table(path), []
    except (ValueError, yaml.YAMLError) as bad:
        return None, [
            error("V1", f"calibration of family '{family.family}': {bad}")
        ]


def _not_found(missing: NotFoundError, board_name: str) -> Finding:
    """Escreve o erro de placa ou família ausente do catálogo.

    Parameters
    ----------
    missing : NotFoundError
        O que não foi achado.
    board_name : str
        A placa sendo lida.

    Returns
    -------
    Finding
        O erro V1.
    """
    where = "boards/" if missing.kind == "board" else "boards/families/"
    owner = "" if missing.kind == "board" else f" of board '{board_name}'"
    return error(
        "V1",
        f"{missing.kind} '{missing.name}'{owner} not found in "
        f"{where} (known: {_known(missing.known)})",
    )


def _catalog_parts(
    catalog: Catalog,
    board_name: str,
    board: Board,
    family: Family,
    fields: PlatformBoardFields,
) -> tuple[
    dict[str, Chip],
    list[Pin] | None,
    CalibrationTable | None,
    dict[str, VideoMode],
    list[Finding],
]:
    """Lê chips, pinos, tabela e modos de vídeo de uma placa.

    Retorna tudo com os achados das leituras.
    """
    chips, found = _chips(
        catalog,
        board_name,
        [m.chip for m in board.memories.values() if m.chip],
    )
    pins, problems = _pins(catalog, board_name, board)
    table, bad_table = _table(catalog, family)
    modes, bad_modes = _video_modes(catalog, fields)
    return (
        chips,
        pins,
        table,
        modes,
        found + problems + bad_table + bad_modes,
    )


def _video_modes(
    catalog: Catalog, fields: PlatformBoardFields
) -> tuple[dict[str, VideoMode], list[Finding]]:
    """Lê o catálogo de modos de vídeo quando a plataforma pede vídeo.

    Parameters
    ----------
    catalog : Catalog
        O catálogo.
    fields : PlatformBoardFields
        Os campos de placa da plataforma.

    Returns
    -------
    tuple of (dict of str to VideoMode, list of Finding)
        Os modos, vazios sem pedido ou com arquivo inválido, e os erros
        V1 de um arquivo inválido.
    """
    if fields.video is None:
        return {}, []
    try:
        return catalog.load_video_modes(), []
    except SchemaError as bad:
        return {}, [
            error("V1", f"video-modes.yaml is invalid: {problem}")
            for problem in bad.problems
        ]


def _context(
    platform: dict[str, Any],
    fields: PlatformBoardFields,
    board_name: str,
    catalog: Catalog,
    accept_inferred_pins: bool,
) -> tuple[Context | None, list[Finding]]:
    """Lê uma placa e o que ela nomeia, prontos para as regras.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.
    fields : PlatformBoardFields
        Os campos de placa dela.
    board_name : str
        A placa a ler.
    catalog : Catalog
        O catálogo.
    accept_inferred_pins : bool
        Se um pino apenas inferido pode ser usado.

    Returns
    -------
    tuple of (Context or None, list of Finding)
        O contexto, None quando a placa ou a família dela não se lê, e
        os erros V1.
    """
    try:
        board = catalog.load_board(board_name)
        family = catalog.load_family(board.family)
    except NotFoundError as missing:
        return None, [_not_found(missing, board_name)]
    except SchemaError as bad:
        return None, [
            error("V1", f"board '{board_name}' is invalid: {problem}")
            for problem in bad.problems
        ]
    chips, pins, table, modes, problems = _catalog_parts(
        catalog, board_name, board, family, fields
    )
    ctx = Context(
        platform,
        fields,
        board,
        BoardCatalog(
            family,
            chips,
            pins,
            _calibrated(catalog, family),
            table,
            modes,
        ),
        (),
        accept_inferred_pins,
        external_regions(platform),
    )
    return ctx, problems


def _needs(
    root: Path, fields: PlatformBoardFields
) -> tuple[tuple[str, ...], list[Finding]]:
    """Reúne os `needs` do fecho do topo da plataforma.

    Parameters
    ----------
    root : Path
        A raiz do workspace, cujos arquivos `paths.yaml` são lidos.
    fields : PlatformBoardFields
        Os campos de placa, que nomeiam o topo.

    Returns
    -------
    tuple of (tuple of str, list of Finding)
        Os tipos de recurso e um erro V2 quando o topo não se resolve.
    """
    if not fields.top:
        return (), []
    try:
        return tuple(closure_needs(root, list(fields.top))), []
    except SourcesError as bad:
        return (), [error("V2", f"top cannot be resolved: {bad}")]


def check_platform(
    platform: dict[str, Any],
    root: Path,
    *,
    accept_inferred_pins: bool = False,
    catalog: Catalog | None = None,
) -> list[Finding]:
    """Confere uma plataforma carregada com as placas que ela nomeia.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.
    root : Path
        A raiz do projeto, onde estão o catálogo e os manifestos.
    accept_inferred_pins : bool, optional
        Se um pino apenas inferido pode ser usado.
    catalog : Catalog, optional
        O catálogo, por padrão o achado a partir da raiz.

    Returns
    -------
    list of Finding
        Erros e avisos, placa por placa. Vazio para uma plataforma que
        não nomeia placa.
    """
    if not declares_board(platform):
        return []
    try:
        fields = parse_platform_fields(platform)
    except SchemaError as bad:
        return [error("schema", f"platform {p}") for p in bad.problems]
    found_catalog = catalog or Catalog.for_root(root)
    needs, found = _needs(root, fields)
    for name in fields.candidates():
        ctx, problems = _context(
            platform, fields, name, found_catalog, accept_inferred_pins
        )
        found += problems
        if ctx is None:
            continue
        ctx = replace(ctx, needs=needs)
        for rule in RULES:
            found += rule(ctx)
    return found


def check_platform_file(
    path: Path,
    root: Path,
    *,
    accept_inferred_pins: bool = False,
) -> list[Finding]:
    """Lê um arquivo de plataforma com a cadeia `extends` e o confere.

    Parameters
    ----------
    path : Path
        O YAML da plataforma.
    root : Path
        A raiz do projeto.
    accept_inferred_pins : bool, optional
        Se um pino apenas inferido pode ser usado.

    Returns
    -------
    list of Finding
        Os erros e avisos.
    """
    return check_platform(
        read_platform_file(path),
        root,
        accept_inferred_pins=accept_inferred_pins,
    )


def fit_report(
    platform: dict[str, Any], board_name: str, catalog: Catalog
) -> tuple[dict[str, Any] | None, list[Finding]]:
    """Estima se uma plataforma cabe numa placa.

    As regras de vídeo (V20 a V22) vêm junto com o cabimento porque o
    framebuffer ocupa blocos de memória e o relógio de pixel ocupa uma
    saída de PLL, e assim o `board generate` recusa as mesmas
    plataformas.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.
    board_name : str
        A placa.
    catalog : Catalog
        O catálogo.

    Returns
    -------
    tuple of (dict or None, list of Finding)
        O relatório de `capacity.json`, None quando a família não tem
        calibração, e os achados do cabimento (V11 a V13, V18) e do
        vídeo (V20 a V22).
    """
    try:
        fields = parse_platform_fields(platform)
    except SchemaError as bad:
        return None, [error("schema", f"platform {p}") for p in bad.problems]
    ctx, found = _context(platform, fields, board_name, catalog, True)
    if ctx is None:
        return None, found
    return capacity_report(ctx), rule_fit(ctx) + rule_video(ctx)
