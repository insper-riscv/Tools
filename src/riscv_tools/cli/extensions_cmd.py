"""O subcomando `extensions`."""

import argparse
import sys

from riscv_tools.cli.common import project_root
from riscv_tools.extensions import TABLE, load_table
from riscv_tools.extensions.sync import sync


def cmd_extensions(args: argparse.Namespace) -> None:
    """Confere (ou reescreve) o que sai da tabela de extensões.

    Parameters
    ----------
    args : argparse.Namespace
        `root`, `write` e `table`.

    Returns
    -------
    None
        Sai com 1 quando há arquivo desatualizado e `--write` não foi
        dado, ou quando o repositório não pode ser conferido.
    """
    try:
        table = load_table(args.table) if args.table else TABLE
        stale = sync(project_root(args), table, write=args.write)
    except (OSError, ValueError) as error:
        print(f"extensions: {error}", file=sys.stderr)
        sys.exit(1)
    for name in stale:
        verb = "rewritten" if args.write else "out of date"
        print(f"extensions: {name} {verb}")
    if stale and not args.write:
        print(
            "extensions: run `riscv-tools --root . extensions --write`",
            file=sys.stderr,
        )
        sys.exit(1)
