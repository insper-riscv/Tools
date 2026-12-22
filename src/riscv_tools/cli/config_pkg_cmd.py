"""O subcomando que escreve o `config_pkg` de uma plataforma."""

import argparse
import sys
from pathlib import Path

from riscv_tools.cli.common import overrides_from, project_root
from riscv_tools.config_package.config_pkg import (
    parse_overrides,
    render_variant,
)
from riscv_tools.memory_map import load_platform


def cmd_generate_config_pkg(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools generate-config-pkg`.

    Escreve o `config_pkg` da plataforma, ou de uma variante dela
    definida com `--set NAME=VALUE` (para a prova formal e para a matriz
    de perfis), em `--output` ou, sem ele, na saída padrão. Não mexe em
    args.config, porque só lê o arquivo de plataforma.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.platform, args.set, args.output e
        args.root.

    Returns
    -------
    None
        Escreve o pacote e sai com status 1 quando a plataforma ou a
        variante é incoerente.
    """
    root = project_root(args)
    platform_file = Path(args.platform)
    if not platform_file.is_absolute():
        platform_file = root / platform_file
    try:
        overrides = parse_overrides(args.set or [])
        text = render_variant(
            load_platform(platform_file, overrides_from(args)),
            platform_file,
            root,
            overrides,
        )
    except ValueError as error:
        print(f"ERROR {error}", file=sys.stderr)
        sys.exit(1)
    if not args.output:
        sys.stdout.write(text)
        return
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    print(f"generated: {output}")
