"""O subcomando que confere um repositório contra os guias."""

import argparse
import sys

from riscv_tools import guides
from riscv_tools.cli.common import project_root


def _print_tools(tools: dict[str, list[str]]) -> None:
    """Imprime uma linha para cada linguagem com as ferramentas dela."""
    for language, names in tools.items():
        print(f"{language}: {', '.join(names)}")


def cmd_check_guides(args: argparse.Namespace) -> None:
    """Implementa o `riscv-tools check-guides`.

    Roda as ferramentas de cada guia sobre as linguagens que o
    repositório tem e relata uma linha para cada violação. Não mexe em
    args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos já lidos da linha de comando: usa args.lang,
        args.format, args.fix, args.list e args.root.

    Returns
    -------
    None
        Imprime o relatório e sai com o status 0 (limpo), 1 (violações),
        2 (uso errado, configuração inválida ou sem `.git`) ou 3 (falta
        uma ferramenta na imagem). Com `--format json` o relatório é o
        único texto impresso.
    """
    names = args.lang.split(",") if args.lang else None
    report = guides.check_guides(
        project_root(args), names, fix=args.fix, only_list=args.list
    )
    as_json = args.format == "json"
    if args.list and not as_json:
        _print_tools(report.tools)
    if report.packaged and not as_json:
        print(
            "check-guides: using the copy of the guides in the package",
            file=sys.stderr,
        )
    text = report.as_json() if as_json else report.as_text()
    if text:
        print(text, file=sys.stderr if report.status else sys.stdout)
    sys.exit(report.status)
