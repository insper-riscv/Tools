"""Auxiliares dos subcomandos, de config, log de execução e manifest."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, NamedTuple

from riscv_tools import (
    run_log,
)
from riscv_tools.board.runtime import override_request, select_for_config
from riscv_tools.config_schema import RunLogSection, view
from riscv_tools.config_views import BuildDir
from riscv_tools.jtag import JtagLink, detect_jtag_hardware
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides, overrides_of
from riscv_tools.settings import load_config


def jtag_link(cfg: dict[str, Any]) -> JtagLink:
    """Monta um JtagLink para o cabo conectado e o chip.

    Com `quartus.jtag_device` definido e sem `--board` nem `--board-id`
    (nem as variáveis de ambiente deles), o cabo é o que tem na cadeia o
    IDCODE daquele dispositivo, ou o que `--cable` força quando o tem.
    Senão a placa é escolhida pelo IDCODE e pela porta USB (veja
    riscv_tools.board.select), e o cabo e o dispositivo vêm dela.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, da qual usa
        quartus.jtag_device, quartus.board, quartus.boards,
        quartus.sdram_debug_instance e quartus.sdram_debug_protocol.

    Returns
    -------
    JtagLink
        Um JtagLink com o hardware_name detectado na hora e o nome de
        dispositivo do chip.
    """
    quartus = cfg["quartus"]
    protocol = quartus.get("sdram_debug_protocol", "capabilities")
    request = override_request(overrides_of(cfg))
    named = request.board_id or request.board
    if quartus["jtag_device"] is None or named:
        selection = select_for_config(cfg, Path.cwd(), overrides_of(cfg))
        return JtagLink(
            hardware_name=selection.cable,
            device_name=selection.device,
            sdram_instance=quartus["sdram_debug_instance"],
            display_digits=quartus.get("display_digits", 6),
            sdram_protocol=protocol,
        )
    return JtagLink(
        hardware_name=detect_jtag_hardware(
            quartus["jtag_device"], request.cable
        ),
        device_name=quartus["jtag_device"],
        sdram_instance=quartus["sdram_debug_instance"],
        display_digits=quartus.get("display_digits", 6),
        sdram_protocol=protocol,
    )


def start_run(
    args: argparse.Namespace, kind: str
) -> tuple[dict[str, Any], Path]:
    """Carrega a configuração, resolve a raiz e abre o log.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos (usa args.config e args.root).
    kind : str
        Nome do diretório de log em run_log.logs_dir.

    Returns
    -------
    tuple[dict[str, Any], Path]
        A configuração carregada e a raiz do projeto.
    """
    cfg = load_config(args.config, overrides_from(args))
    root = project_root(args)
    run_log.start(root, kind, view(cfg, "run_log", RunLogSection).logs_dir)
    return cfg, root


def start_certification(
    args: argparse.Namespace, kind: str
) -> tuple[dict[str, Any], Path]:
    """Inicia uma certificação, aplicando a troca de --extensions.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos (usa também args.extensions).
    kind : str
        Nome do diretório de log em run_log.logs_dir.

    Returns
    -------
    tuple[dict[str, Any], Path]
        A configuração carregada e a raiz do projeto.
    """
    cfg, root = start_run(args, kind)
    if args.extensions is not None:
        cfg["act"]["extensions"] = args.extensions
    return cfg, root


def load_manifest(
    args: argparse.Namespace, manifest_dir: Path, emit: str
) -> tuple[Path, list[dict[str, Any]]]:
    """Lê o manifest.json de uma execução ou sai se ele falta.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos (usa args.manifest).
    manifest_dir : Path
        Diretório que guarda o manifest.json padrão.
    emit : str
        Valor de `compile --emit` que escreve o manifest, para a dica
        impressa quando o arquivo falta.

    Returns
    -------
    tuple[Path, list[dict[str, Any]]]
        O caminho do manifest e as entradas lidas dele.
    """
    manifest_path = (
        Path(args.manifest)
        if args.manifest
        else manifest_dir / "manifest.json"
    )
    if not manifest_path.is_file():
        print(
            f"{manifest_path} not found; run "
            f"`riscv-tools compile --emit {emit}` first",
            file=sys.stderr,
        )
        sys.exit(1)
    manifest: list[dict[str, Any]] = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )
    return manifest_path, manifest


class _RealRun(NamedTuple):
    """O que um subcomando precisa para um manifest no hardware real."""

    cfg: dict[str, Any]
    root: Path
    build_dir: Path
    manifest_path: Path
    manifest: list[dict[str, Any]]


def start_real_run(args: argparse.Namespace, kind: str) -> _RealRun:
    """Inicia uma execução sobre o manifest compilado para a placa.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos (usa args.config, args.root e args.manifest).
    kind : str
        Nome do diretório de log em run_log.logs_dir.

    Returns
    -------
    _RealRun
        A configuração, a raiz do projeto, o diretório de construção
        real, o caminho do manifest e as entradas dele.
    """
    cfg, root = start_run(args, kind)
    build_dir = root / view(cfg, "paths", BuildDir).build_dir / "real"
    manifest_path, manifest = load_manifest(args, build_dir, "mif")
    return _RealRun(cfg, root, build_dir, manifest_path, manifest)


def project_root(args: argparse.Namespace) -> Path:
    """Resolve a raiz do projeto que consome, para um subcomando.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos.

    Returns
    -------
    Path
        Path(args.root).resolve() com --root, senão o diretório atual.
    """
    return Path(args.root).resolve() if args.root else Path.cwd()


def platform_file(args: argparse.Namespace, root: Path) -> Path:
    """Resolve o `--platform` de um subcomando contra a raiz.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.platform.
    root : Path
        A raiz do projeto.

    Returns
    -------
    Path
        O arquivo de plataforma, absoluto.
    """
    platform = Path(args.platform)
    return platform if platform.is_absolute() else root / platform


def overrides_from(args: argparse.Namespace) -> RunOverrides:
    """Lê as opções globais que a linha de comando montou.

    Parameters
    ----------
    args : argparse.Namespace
        Os argumentos do subcomando.

    Returns
    -------
    RunOverrides
        As opções globais, ou vazias se os argumentos não as trazem.
    """
    found = getattr(args, "overrides", NO_OVERRIDES)
    return found if isinstance(found, RunOverrides) else NO_OVERRIDES
