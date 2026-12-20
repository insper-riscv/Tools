"""O subcomando que escreve a config de plataforma do consumidor."""

import argparse
import sys
from pathlib import Path

from riscv_tools import platform_sync
from riscv_tools.cli.app_cmd import run_platform
from riscv_tools.cli.common import project_root


def cmd_platform(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools platform`.

    `show`, `apply` e `check` são a interface JSON do app, e o que segue
    é o `sync`.

    Lê a configuração da plataforma, põe a pasta do submódulo da
    plataforma na frente dos caminhos dela e escreve o resultado, ou com
    --check falha quando o arquivo no disco não é o que seria escrito.
    Não mexe em args.config, pois só lê e escreve os arquivos nomeados
    pelos próprios argumentos.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.action, args.source, args.prefix,
        args.output, args.check e args.root.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 quando o --check acha o
        arquivo ausente ou diferente.
    """
    if args.action != "sync":
        run_platform(args)
        return
    if not (args.source and args.prefix and args.output):
        print(
            "platform sync needs --source, --prefix and --output",
            file=sys.stderr,
        )
        sys.exit(2)
    root = project_root(args)
    source = root / args.source
    output = root / args.output
    config = platform_sync.rebase(platform_sync.flatten(source), args.prefix)
    text = platform_sync.render(config, args.source, args.prefix)
    if args.check:
        problems = platform_sync.check_output(output, text)
        for problem in problems:
            print(f"PLATFORM {problem}", file=sys.stderr)
        if problems:
            sys.exit(1)
        print(f"platform OK: {Path(args.output)}")
        return
    platform_sync.write_output(output, text)
    print(f"platform synced: {Path(args.output)}")
