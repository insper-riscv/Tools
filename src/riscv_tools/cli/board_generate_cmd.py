"""O subcomando que gera o projeto Quartus de uma placa."""

import argparse
import sys
from pathlib import Path

from riscv_tools.board_equivalence import HandWritten, compare
from riscv_tools.board_generate import (
    Generated,
    ProjectCatalogs,
    ProjectOptions,
    ProjectRequest,
    build,
)
from riscv_tools.board_inputs import InputError
from riscv_tools.cli.common import project_root
from riscv_tools.pin_assignments import PinError
from riscv_tools.pll_generator import PllError
from riscv_tools.quartus_values import QuartusValueError
from riscv_tools.sdc_generator import SdcError
from riscv_tools.sources import SourcesError


def _compare(args: argparse.Namespace, result: Generated) -> bool:
    """Imprime o relatório de equivalência contra os arquivos à mão.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.hand_qsf, args.hand_sdc e
        args.hand_pll.
    result : Generated
        O projeto gerado.

    Returns
    -------
    bool
        Verdadeiro quando o gerado cobre o escrito à mão.
    """
    pick = {
        suffix: next(t for n, t in result.files.items() if n.endswith(suffix))
        for suffix in (".qsf", ".sdc", "_pll.v")
    }
    hand = HandWritten(
        Path(args.hand_qsf).read_text(encoding="utf-8"),
        Path(args.hand_sdc).read_text(encoding="utf-8"),
        Path(args.hand_pll).read_text(encoding="utf-8"),
    )
    report = compare(
        hand,
        HandWritten(pick[".qsf"], pick[".sdc"], pick["_pll.v"]),
        renames={Path(args.hand_pll).stem: f"{result.name}_pll"},
        ignored_sources=frozenset(args.ignore_source),
    )
    print(report.render(), end="")
    return report.equivalent


def _require_all_hand_files(args: argparse.Namespace) -> None:
    """Recusa o relatório de equivalência pedido pela metade.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.hand_qsf, args.hand_sdc e
        args.hand_pll.

    Returns
    -------
    None
        Sai com status 2 quando só algumas das três opções são dadas.
    """
    given = [args.hand_qsf, args.hand_sdc, args.hand_pll]
    if any(given) and not all(given):
        print(
            "board generate: --hand-qsf, --hand-sdc and --hand-pll go "
            "together",
            file=sys.stderr,
        )
        sys.exit(2)


def cmd_board_generate(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools board generate`.

    Escreve o projeto Quartus de uma plataforma numa placa em
    `--out/<platform>-<board>/` e, pelo mesmo código do
    `generate-memory-map`, os arquivos do mapa de memória que a
    plataforma pede em `generate`. Com `--check`, não escreve nada e
    falha quando um arquivo no disco difere. Com `--hand-qsf`,
    `--hand-sdc` e `--hand-pll`, imprime também o relatório de
    equivalência contra os arquivos escritos à mão. Falha quando o
    `boot_memory_init.mif` falta ao lado da plataforma, a não ser que
    `--no-boot-image` diga que o projeto só é medido ou recebe a imagem
    depois. Não mexe em args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos do subcomando `board generate`.

    Returns
    -------
    None
        Sai com status 2 quando uma entrada é inválida e com status 1
        quando o relatório de equivalência acha uma diferença.
    """
    _require_all_hand_files(args)
    root = project_root(args)
    try:
        built = build(
            ProjectRequest(
                root=root,
                platform=args.platform,
                out=args.out,
                catalogs=ProjectCatalogs(
                    board=args.select_board,
                    boards_dir=args.boards_dir,
                    chips_dir=args.chips_dir,
                ),
                options=ProjectOptions(
                    targets=tuple(args.target),
                    seed=args.seed,
                    accept_inferred=args.accept_inferred_pins,
                    check=args.check,
                    require_boot_image=not args.no_boot_image,
                ),
            )
        )
    except (
        InputError,
        PinError,
        PllError,
        QuartusValueError,
        SdcError,
        SourcesError,
    ) as error:
        print(f"board generate: {error}", file=sys.stderr)
        sys.exit(2)
    for warning in built.generated.warnings:
        print(warning, file=sys.stderr)
    if built.problems:
        for problem in built.problems:
            print(f"board generate: {problem}", file=sys.stderr)
        sys.exit(1)
    if not args.check:
        print(f"project written to {built.folder}")
        for path in built.map_files:
            print(f"generated: {path.relative_to(root)}")
    if args.hand_qsf and not _compare(args, built.generated):
        sys.exit(1)
