"""O subcomando que confere o catálogo de placas."""

import argparse
import sys

from riscv_tools.board_check import check_catalog
from riscv_tools.board_schema import Catalog
from riscv_tools.cli.common import project_root


def cmd_check_boards(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-boards`.

    Lê todo arquivo de placa, família, chip e pinos do catálogo achado a
    partir da raiz e os confere com os esquemas e entre si. Não mexe em
    args.config, porque só lê o catálogo.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.root.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 em qualquer problema.
    """
    catalog = Catalog.for_root(project_root(args))
    problems = check_catalog(catalog)
    if problems:
        for problem in problems:
            print(f"BOARDS {problem}", file=sys.stderr)
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        sys.exit(1)
    print(
        f"boards OK: {len(catalog.board_names())} boards, "
        f"{len(catalog.family_names())} families, "
        f"{len(catalog.chip_names())} chips"
    )
