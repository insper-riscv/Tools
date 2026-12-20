"""Os subcomandos do guia de estilo VHDL, que o VSG faz valer."""

import argparse
import sys

from riscv_tools import vhdl_style
from riscv_tools.cli.common import project_root


def cmd_check_vhdl_style(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-vhdl-style`.

    Um atalho para o VSG, que o roda com a configuração e as regras
    locais do projeto sobre os arquivos que o `vhdl-files` lista. Por
    padrão aplica as regras que o gate do CI exige, e `--full` aplica
    todas as regras de `vsg.yaml`. Não mexe em args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.full e args.root.

    Returns
    -------
    None
        Imprime a saída do VSG e sai com status 1 quando ele relata uma
        violação.
    """
    status, output = vhdl_style.run_vsg(project_root(args), args.full)
    print(output, end="", file=sys.stderr if status else sys.stdout)
    if status:
        sys.exit(1)
    print("vhdl style OK")


def cmd_vsg_config(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools vsg-config`.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.board.

    Returns
    -------
    None
        Imprime o caminho do `vsg.yaml` ou da camada da placa.
    """
    print(vhdl_style.BOARD_CONFIG if args.board else vhdl_style.CONFIG)


def cmd_vsg_rules(_args: argparse.Namespace) -> None:
    """Implementa `riscv-tools vsg-rules`.

    Parameters
    ----------
    _args : argparse.Namespace
        Argumentos lidos, sem uso.

    Returns
    -------
    None
        Imprime o caminho da pasta com as regras locais.
    """
    print(vhdl_style.LOCAL_RULES)


def cmd_vhdl_files(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools vhdl-files`.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.board e args.root.

    Returns
    -------
    None
        Imprime os arquivos VHDL que o guia de estilo cobre, um por
        linha, relativos à raiz.
    """
    for relative in vhdl_style.vhdl_files(project_root(args), args.board):
        print(relative)
