"""O subcomando que cria um projeto para uma placa conhecida."""

import argparse
import subprocess
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from riscv_tools import memory_map, new_project
from riscv_tools.app_api import base as app_base
from riscv_tools.app_api import envelope, spec_file
from riscv_tools.app_api.envelope import ApiError, Reply
from riscv_tools.cli.common import overrides_from
from riscv_tools.new_project import ProjectSpec


def _spec(args: argparse.Namespace) -> ProjectSpec:
    """Lê da linha de comando as escolhas do projeto.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.project_title, args.project_board,
        args.project_profile, args.instr, args.data, args.icache,
        args.dcache, args.target, args.console e args.software.

    Returns
    -------
    ProjectSpec
        As escolhas. Uma opção de memória não dada fica None.

    Raises
    ------
    ValueError
        Se o nome ou a placa falta, ou um tamanho ou uma cache está
        malformado.
    """
    needs_board = args.target == "fpga"
    if args.project_title is None or (
        needs_board and args.project_board is None
    ):
        raise ValueError("give --new and --board, or --spec")
    title = new_project.check_title(args.project_title)
    return ProjectSpec(
        name=new_project.slugify(title),
        title=title,
        board=args.project_board or "",
        target=args.target,
        software=args.software,
        console=args.console,
        profile=args.project_profile,
        instr_bytes=None
        if args.instr is None
        else new_project.parse_size(args.instr),
        data_bytes=None
        if args.data is None
        else new_project.parse_size(args.data),
        peripherals=(
            ()
            if args.project_peripherals is None
            else new_project.parse_peripherals(args.project_peripherals)
        ),
        icache_bits=(
            None
            if args.icache is None
            else new_project.parse_cache(args.icache)
        ),
        dcache_bits=(
            None
            if args.dcache is None
            else new_project.parse_cache(args.dcache)
        ),
    )


def _workspace_maker(args: argparse.Namespace) -> Callable[[Path], None]:
    """Escolhe como o workspace do projeto é feito.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.base e args.source.

    Returns
    -------
    Callable of Path
        Copia a base local de `--base` ou baixa de `--source`.
    """
    if args.base:
        return partial(app_base.copy_base, Path(args.base))
    return partial(new_project.fetch_workspace, args.source)


def _request(
    args: argparse.Namespace, spec: ProjectSpec, *, generate: bool
) -> new_project.Request:
    """Monta o pedido de um projeto a partir da linha de comando."""
    return new_project.Request(
        spec,
        Path(args.dir),
        _workspace_maker(args),
        Path(args.repo) if args.repo else None,
        generate,
        args.lang,
    )


def _paths(project: new_project.Project) -> dict[str, Any]:
    """Descreve um projeto como o contrato faz."""
    folder = project.created.folder
    config = folder / "config.yaml"
    return {
        "project": str(project.folder),
        "workspace": str(project.workspace),
        "slug": folder.name,
        "platform": project.created.platform.as_posix(),
        "config": config.as_posix()
        if (project.workspace / config).is_file()
        else None,
    }


def _from_spec(args: argparse.Namespace) -> Reply:
    """Cria o projeto que um documento de especificação pede.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.spec e os das pastas.

    Returns
    -------
    Reply
        Os caminhos do projeto.

    Raises
    ------
    ApiError
        Se o documento ou uma escolha não é aceito ou uma etapa falha.
    """
    text = (
        sys.stdin.read()
        if args.spec == "-"
        else Path(args.spec).read_text(encoding="utf-8")
    )
    asked = spec_file.read_spec(text)
    spec = asked.spec
    data: dict[str, Any] = {"target": spec.target, "board": spec.board or None}
    try:
        project = new_project.create_project(
            _request(args, spec, generate=asked.generate)
        )
    except new_project.GenerationError as error:
        data |= _paths(error.project) | {"generated": False}
        raise ApiError("generation_failed", str(error), data=data) from error
    except new_project.ChoiceError as error:
        raise ApiError(error.code, str(error)) from error
    return Reply(data | _paths(project) | {"generated": asked.generate})


def cmd_new_project(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools new-project`.

    Baixa o `Platform` e os módulos (ou copia a base de `--base`, ou usa
    o workspace de `--repo`), escreve a plataforma da placa a partir das
    escolhas, a lista em `paths.yaml`, gera os arquivos que vêm dela
    e imprime uma ajuda curta. Com `--spec`, as escolhas vêm de um
    documento JSON e a resposta também é um. Não mexe em args.config.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos do `new-project`.

    Returns
    -------
    None
        Imprime a ajuda ou o documento. Sai com status 1 quando uma
        escolha não é aceita, o download falha ou uma etapa de geração
        falha.
    """
    if args.spec:
        envelope.run("new-project", partial(_from_spec, args))
    try:
        spec = _spec(args)
        project = new_project.create_project(
            _request(args, spec, generate=not args.no_generate)
        )
    except (
        ValueError,
        OSError,
        RuntimeError,
        ApiError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"new-project: {error}", file=sys.stderr)
        sys.exit(1)
    created = project.created
    platform = memory_map.load_platform(
        project.workspace / created.platform, overrides_from(args)
    )
    print(
        new_project.render_help(
            args.lang,
            new_project.Summary(
                project.folder,
                project.workspace,
                created.folder,
                spec.board or spec.target,
                platform,
                spec.display,
            ),
        )
    )
