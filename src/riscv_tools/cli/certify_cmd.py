"""Os subcomandos `certify` e `certify-board`."""

import argparse
import sys

from riscv_tools import (
    certify,
)
from riscv_tools.certify.board import VERDICTS, find_elfs
from riscv_tools.cli.common import jtag_link, start_certification
from riscv_tools.config_schema import view
from riscv_tools.config_views import BuildDir, OptionalBuildDir


def cmd_certify(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools certify`.

    Constrói os ELFs autoverificáveis do alvo ACT4 deste projeto com o
    `make` do próprio ACT4 (act.vendor_dir) e roda cada um no
    cocotb/GHDL. Precisa de um GCC RISC-V e do toolchain Ruby, Bundler e
    UDB do ACT4, mas de nada do toolchain de hardware real. Tudo o que
    imprime também vai para
    <run_log.logs_dir>/certification/latest.log.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.root e args.extensions
        (quando dado, vale mais que act.extensions do config.yaml).

    Returns
    -------
    None
        Imprime um resumo PASS/FAIL. Sai com status 1 se algum teste
        falhou ou se nenhum ELF foi produzido (veja certify.run_suite).
    """
    cfg, root = start_certification(args, "certification")
    build_dir = root / view(cfg, "paths", BuildDir).build_dir / "act"

    results = certify.run_suite(cfg, root, build_dir)

    print("\n=== Summary ===")
    for name, ok in results.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not results or not all(results.values()):
        sys.exit(1)


def cmd_certify_board(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools certify-board`.

    Constrói os ELFs ACT4 do alvo com SDRAM e roda cada um na placa. O
    host escreve o ELF na SDRAM pela porta de depuração, reinicia o core
    e lê a palavra HTIF `tohost`. A placa já precisa estar programada
    com a plataforma da SDRAM.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com args.config, args.root, args.only (nomes
        de ELF separados por vírgula, opcional), args.extensions (vale
        mais que act.extensions), args.skip_build e args.build_only
        (constrói os ELFs e para, sem placa).

    Returns
    -------
    None
        Imprime um resultado por ELF e um resumo. Sai com status 1 se
        algum ELF não passou.
    """
    cfg, root = start_certification(args, "certification-board")
    if args.build_only:
        elfs = find_elfs(cfg["act"], root, None, build=True)
        print(f"{len(elfs)} ELFs built")
        return
    only = [n for n in args.only.split(",") if n] if args.only else None
    results = certify.run_suite_on_board(
        cfg,
        root,
        root
        / (view(cfg, "paths", OptionalBuildDir).build_dir or "build")
        / "act-board",
        jtag_link(cfg),
        only,
        build=not args.skip_build,
    )

    print("\n=== Summary ===")
    for name, passed in results.items():
        verdict = VERDICTS[passed]
        print(f"  {verdict}  {name}")
    if not results or not all(v is True for v in results.values()):
        sys.exit(1)
