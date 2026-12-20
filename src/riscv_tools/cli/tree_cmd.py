"""O subcomando que confere o layout de um repositório."""

import argparse
import sys

from riscv_tools import check_names, tree_check
from riscv_tools.cli.common import project_root


def cmd_check_tree(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-tree`.

    Falha quando a árvore do repositório quebra uma regra do tipo dele
    (veja tree_check.check_tree). Não mexe em args.config, pois só lê os
    arquivos do repositório.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.kind, args.only e args.root.

    Returns
    -------
    None
        Imprime o resultado. Sai com status 1 em qualquer problema e com
        status 2 numa regra desconhecida.
    """
    root = project_root(args)
    only = args.only.split(",") if args.only else None
    try:
        problems = tree_check.check_tree(root, args.kind, only)
        names = only or tree_check.rule_names(args.kind)
    except ValueError as error:
        print(f"check-tree: {error}", file=sys.stderr)
        sys.exit(2)
    if problems:
        for problem in problems:
            print(f"TREE {problem}", file=sys.stderr)
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        sys.exit(1)
    print(f"tree OK: {args.kind}, rules {', '.join(names)}")


def cmd_check_names(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-names`.

    Falha quando um arquivo rastreado do repositório escreve um nome que
    a configuração e o RTL já não aceitam.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.root.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 em qualquer nome recusado.
    """
    found = check_names.check(project_root(args))
    if found:
        for item in found:
            print(f"NAME {item}", file=sys.stderr)
        print(f"{len(found)} problem(s)", file=sys.stderr)
        sys.exit(1)
    print("names OK")
