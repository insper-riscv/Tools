"""O subcomando que empacota, confere e envia a imagem de um banco."""

import argparse
import sys
from pathlib import Path

from riscv_tools import flash_image, flash_load, sdram_windows
from riscv_tools.cli.common import jtag_link, overrides_from, project_root
from riscv_tools.cli.sdram_window_args import banks_of, windows_of
from riscv_tools.memory_choice import banks
from riscv_tools.memory_map import evaluate, load_platform
from riscv_tools.settings import load_config


def _bank_size(args: argparse.Namespace) -> int | None:
    """Acha o tamanho do banco em que a imagem precisa caber.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.platform, args.bank e args.root.

    Returns
    -------
    int or None
        O tamanho do banco na plataforma, ou None sem banco.

    Raises
    ------
    flash_image.ImageError
        Se só um de --platform e --bank é dado, ou se a plataforma não
        tem esse banco.
    """
    if args.bank is None and args.platform is None:
        return None
    if args.bank is None or args.platform is None:
        raise flash_image.ImageError("--platform and --bank go together")
    platform = load_platform(
        project_root(args) / args.platform, overrides_from(args)
    )
    for bank in banks.bank_list(platform):
        if str(bank["name"]) == args.bank:
            return evaluate(bank["size"])
    raise flash_image.ImageError(f"the platform has no bank {args.bank}")


def _pack(args: argparse.Namespace) -> None:
    """Escreve a imagem de um programa."""
    if args.output is None:
        raise flash_image.ImageError("--output is required to pack")
    payload = Path(args.input).read_bytes()
    image = flash_image.pack(payload, args.version, _bank_size(args))
    Path(args.output).write_bytes(image)
    print(
        f"flash-image: {args.output}, version {args.version}, "
        f"{len(image)} bytes"
    )


def _verify(args: argparse.Namespace) -> None:
    """Confere uma imagem com o cabeçalho dela."""
    header = flash_image.verify(Path(args.input).read_bytes())
    print(
        f"flash-image OK: version {header.version}, {header.size} bytes, "
        f"CRC 0x{header.crc:08X}"
    )


def _send_debug(args: argparse.Namespace, image: bytes) -> None:
    """Escreve uma imagem no banco dela pela porta de depuração."""
    cfg = load_config(args.config, overrides_from(args))
    if args.bank is None:
        raise flash_image.ImageError("--via debug needs --bank")
    try:
        window = sdram_windows.window_named(windows_of(args, cfg), "INSTR")
        known = banks_of(args, cfg)
        if args.bank not in known:
            raise flash_image.ImageError(f"no bank {args.bank}")
        flash_load.load_flash(
            jtag_link(cfg),
            window,
            flash_load.FlashImage(
                known[args.bank][0], image, flash_image.HEADER_SIZE
            ),
            report=print,
        )
    except (flash_load.FlashLoadError, sdram_windows.WindowError) as error:
        raise flash_image.ImageError(str(error)) from error


def _send(args: argparse.Namespace) -> None:
    """Envia uma imagem ao programa que a recebe."""
    if args.config is None:
        raise flash_image.ImageError("--config is required to send")
    image = Path(args.input).read_bytes()
    flash_image.verify(image)
    if args.via == "debug":
        _send_debug(args, image)
        return
    link = jtag_link(load_config(args.config, overrides_from(args)))

    def show(chunk: bytes) -> None:
        sys.stdout.buffer.write(chunk)
        sys.stdout.buffer.flush()

    count = flash_image.send_image(link, image, show)
    print(f"flash-image: sent {count} bytes", file=sys.stderr)


def cmd_flash_image(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools flash-image`.

    Empacota um programa na imagem de um banco da memória de instruções,
    confere uma imagem ou a envia ao programa que atualiza a memória de
    instruções. Só o `send` precisa da configuração do projeto.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.action, args.input, args.output,
        args.version, args.platform, args.bank, args.root e args.config.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 quando a imagem ou os
        argumentos são inválidos.
    """
    actions = {"pack": _pack, "verify": _verify, "send": _send}
    try:
        actions[args.action](args)
    except flash_image.ImageError as error:
        print(f"flash-image: {error}", file=sys.stderr)
        sys.exit(1)
