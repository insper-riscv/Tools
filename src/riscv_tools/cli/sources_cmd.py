"""O subcomando que lista os arquivos fonte de um alvo."""

import argparse
import sys

from riscv_tools.cli.common import project_root
from riscv_tools.sources import SourcesError, ordered_sources


def cmd_sources(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools sources`.

    Imprime, um por linha, os arquivos dos alvos em ordem de análise
    (veja sources.ordered_sources). Não mexe em args.config, porque só
    lê os manifestos `provides`.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.target, args.variant e args.root.

    Returns
    -------
    None
        Imprime os caminhos e sai com status 2 quando um alvo ou um
        manifesto é inválido.
    """
    root = project_root(args)
    try:
        paths = ordered_sources(
            root, args.target, getattr(args, "variant", None) or ""
        )
    except SourcesError as error:
        print(f"sources: {error}", file=sys.stderr)
        sys.exit(2)
    for path in paths:
        print(path)
