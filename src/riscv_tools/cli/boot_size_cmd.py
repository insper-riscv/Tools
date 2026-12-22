"""O subcomando que mede a memória de boot de uma plataforma."""

import argparse
import sys
import tempfile
from pathlib import Path

from riscv_tools import boot_size
from riscv_tools.cli.common import overrides_from, platform_file, project_root


def cmd_check_boot_size(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-boot-size`.

    Monta o `boot_memory.S` de uma plataforma com o toolchain e falha
    quando ele não cabe na BOOT_MEMORY (veja
    boot_size.measure_boot_size). Não mexe em args.config, porque o
    arquivo de plataforma nomeia tudo o que ele lê.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.platform, args.gcc, args.objdump,
        args.build_dir e args.root.

    Returns
    -------
    None
        Imprime o resultado. Sai com status 1 quando a memória de boot é
        grande demais e com status 2 quando não há o que medir ou o
        toolchain falha.
    """
    root = project_root(args)
    platform = platform_file(args, root)
    with tempfile.TemporaryDirectory() as scratch:
        build_dir = Path(args.build_dir or scratch)
        try:
            size = boot_size.measure_boot_size(
                platform,
                root,
                build_dir,
                boot_size.BootTools(args.gcc, args.objdump),
                overrides_from(args),
            )
        except ValueError as error:
            print(f"check-boot-size: {error}", file=sys.stderr)
            sys.exit(2)
    message = boot_size.boot_size_message(size)
    if not size.fits:
        print(message, file=sys.stderr)
        sys.exit(1)
    print(message)
