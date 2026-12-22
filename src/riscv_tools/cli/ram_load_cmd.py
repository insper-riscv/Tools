"""O subcomando `load-data`: carrega arquivos na SDRAM e dispara."""

import argparse
import sys
from pathlib import Path
from typing import Any, cast

from riscv_tools import ram_load, ram_target, sdram_windows
from riscv_tools.cli.common import jtag_link, overrides_from
from riscv_tools.config_schema import raw_section
from riscv_tools.jtag import JtagLink
from riscv_tools.settings import load_config

DEFAULT_MAGIC = 0x4D4F4F44


def _launch(args: argparse.Namespace, memory: dict[str, Any]) -> Any:
    """Decide a palavra de lançamento do pedido.

    Parameters
    ----------
    args : argparse.Namespace
        Usa args.no_launch, args.launch_address e args.magic.
    memory : dict of {str: Any}
        A seção `memory` da configuração, de onde vem `launch_addr`.

    Returns
    -------
    Launch or None
        A palavra de lançamento, ou `None` com `--no-launch`.
    """
    if args.no_launch:
        return None
    address = args.launch_address
    if address is None:
        address = memory.get("launch_addr")
    if address is None:
        sys.exit(
            "load-data: o mapa não reserva `launch`; passe "
            "--launch-address ou --no-launch"
        )
    return ram_load.Launch(address=int(address), magic=args.magic)


def _segments(args: argparse.Namespace, base: int) -> list[Any]:
    """Monta os segmentos do pedido.

    Parameters
    ----------
    args : argparse.Namespace
        Usa args.binary, args.address, args.wad e args.wad_address.
    base : int
        Base da SDRAM, o endereço padrão do binário.

    Returns
    -------
    list of Segment
        O binário e, quando dado, a WAD.
    """
    address = base if args.address is None else args.address
    segments = [
        ram_load.segment_from_file("binary", Path(args.binary), address)
    ]
    if args.wad is not None:
        if args.wad_address is None:
            sys.exit("load-data: --wad exige --wad-address")
        segments.append(
            ram_load.segment_from_file("wad", Path(args.wad), args.wad_address)
        )
    return segments


def _where(
    cfg: dict[str, Any], link: JtagLink
) -> tuple[ram_target.SegmentedRam | None, int]:
    """Diz como a carga chega à memória de dados.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração do projeto.
    link : JtagLink
        A placa, para as instâncias de memória.

    Returns
    -------
    tuple of (SegmentedRam or None, int)
        A memória de dados por partes, ou None e a palavra da SDRAM onde
        ela começa.
    """
    if raw_section(cfg, "memory").get("data_segments"):
        target = ram_target.target_from_config(cfg, link)
        return cast("ram_target.SegmentedRam", target), 0
    window = sdram_windows.windows_from_config(cfg).get("DATA")
    return None, 0 if window is None else window.offset // 4


def cmd_load_ram(args: argparse.Namespace) -> None:
    """Implement `riscv-tools load-data`.

    Carrega o binário (e a WAD) na SDRAM pela porta de debug, confere
    por leitura de volta e escreve a magia em `launch` por último.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.binary, args.address,
        args.wad, args.wad_address, args.launch_address, args.magic,
        args.no_launch e args.no_verify.

    Returns
    -------
    None
        Sai com erro, antes de abrir o cabo, quando a memória de dados é
        mantida em lógica.
    """
    cfg = load_config(args.config, overrides_from(args))
    memory = raw_section(cfg, "memory")
    if memory.get("data_storage") == "lut":
        sys.exit(
            "load-data: the data memory is kept in logic (memory.data "
            "storage: lut) and JTAG cannot reach it"
        )
    base = int(memory["data_base"])
    words = memory.get("data_words")
    segments = _segments(args, base)
    launch = _launch(args, memory)
    link = jtag_link(cfg)
    target, chip_words = _where(cfg, link)
    try:
        ram_load.load_ram(
            link,
            segments,
            base,
            launch,
            ram_load.LoadOptions(
                data_bytes=None if words is None else int(words) * 4,
                verify=not args.no_verify,
                chip_words=chip_words,
                report=print,
                target=target,
            ),
        )
    except (ram_load.LoadError, ram_load.VerifyError) as error:
        sys.exit(f"load-data: {error}")
