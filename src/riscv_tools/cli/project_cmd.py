"""O subcomando que trabalha num projeto do `new-project`."""

import argparse
import sys
from functools import partial
from pathlib import Path

from riscv_tools import memory_map, project
from riscv_tools.app_api import base as app_base
from riscv_tools.app_api import envelope
from riscv_tools.app_api.envelope import ApiError, Reply
from riscv_tools.cli.common import overrides_from
from riscv_tools.migrate.command import MigrateRequest, migrate
from riscv_tools.process import NO_LIMIT, run_tool


def _find(args: argparse.Namespace) -> tuple[Path, project.Manifest]:
    """Acha o projeto em que o comando trabalha.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.dir.

    Returns
    -------
    tuple of (Path, Manifest)
        A pasta do projeto e o manifest dele. Sai com status 1 quando
        não há nenhum.
    """
    try:
        return project.find_manifest(Path(args.dir).resolve())
    except (FileNotFoundError, ValueError) as error:
        print(f"project: {error}", file=sys.stderr)
        sys.exit(1)


def _run(command: list[str], cwd: Path) -> None:
    """Roda um comando e sai com o status dele quando falha.

    Parameters
    ----------
    command : list of str
        O comando.
    cwd : Path
        A pasta de trabalho.
    """
    print("+", " ".join(command), flush=True)
    status = run_tool(
        command, cwd=cwd, check=False, timeout=NO_LIMIT
    ).returncode
    if status:
        sys.exit(status)


def _flash(folder: Path, manifest: project.Manifest, image: Path) -> None:
    """Programa a placa com uma imagem.

    Parameters
    ----------
    folder : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.
    image : Path
        O `.mif` do programa.
    """
    try:
        command = project.flash_command(folder, manifest, image)
    except (FileNotFoundError, ValueError) as error:
        print(f"project: {error}", file=sys.stderr)
        sys.exit(1)
    _run(command, project.flash_folder(folder, manifest))


def _build(folder: Path, manifest: project.Manifest, stop_after: str) -> None:
    """Compila o projeto Quartus de um projeto com placa.

    Parameters
    ----------
    folder : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.
    stop_after : str
        A última etapa do Quartus a rodar.
    """
    try:
        command = project.build_command(folder, manifest, stop_after)
    except ValueError as error:
        print(f"project: {error}", file=sys.stderr)
        sys.exit(1)
    _run(command, manifest.repo_path(folder))


def _doctor(folder: Path, manifest: project.Manifest) -> None:
    """Imprime as checagens do projeto e sai com 1 se uma falha.

    Parameters
    ----------
    folder : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.
    """
    checks = [
        *project.check_files(folder, manifest),
        *project.check_quartus(),
        project.check_cable(
            idcode=project.board_idcode(
                manifest.repo_path(folder), manifest.board
            )
        ),
    ]
    print(project.render(checks))
    if not project.passed(checks):
        sys.exit(1)


def _migrate(args: argparse.Namespace) -> Reply:
    """Roda `project migrate` a partir da linha de comando.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.dir, args.migrate_board, args.to,
        args.base e args.dry_run.

    Returns
    -------
    Reply
        O projeto novo e o que ficou pendente.

    Raises
    ------
    ApiError
        Se uma opção falta ou a migração é recusada.
    """
    if not args.migrate_board or not args.to:
        raise ApiError("invalid_request", "migrate needs --board and --to")
    base = Path(args.base) if args.base else app_base.default_base()
    return migrate(
        MigrateRequest(
            Path(args.dir),
            args.migrate_board,
            Path(args.to),
            base,
            args.dry_run,
        )
    )


def cmd_project(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools project`.

    Trabalha no projeto cujo `project.yaml` está em `--dir` ou acima.
    `build` compila o projeto Quartus sem programar a placa, `flash`
    programa a placa com uma imagem segurando a trava dela, `doctor`
    confere os arquivos, as ferramentas do Quartus e o cabo JTAG, e
    `help` imprime como compilar e rodar um programa. `migrate` responde
    um documento JSON, pois faz o projeto de outra placa numa pasta nova
    e nunca escreve no original. Não mexe em args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.action, args.target, args.dir,
        args.stop_after, args.lang e os do `migrate`.

    Returns
    -------
    None
        Sai com o status do comando que falhou.
    """
    if args.action == "migrate":
        envelope.run("project.migrate", partial(_migrate, args))
    folder, manifest = _find(args)
    repo = manifest.repo_path(folder)
    if args.action == "doctor":
        _doctor(folder, manifest)
    elif args.action == "help":
        platform = memory_map.load_platform(
            repo / manifest.platform / "platform.yaml", overrides_from(args)
        )
        render = (
            project.render_base_help
            if manifest.has_platform_base(folder)
            else project.render_tests_help
        )
        print(render(args.lang, manifest, platform))
    elif args.action == "build":
        _build(folder, manifest, args.stop_after)
    elif args.target is None or not Path(args.target).is_file():
        print("project: flash needs the .mif of a program", file=sys.stderr)
        sys.exit(1)
    else:
        _flash(folder, manifest, Path(args.target))
