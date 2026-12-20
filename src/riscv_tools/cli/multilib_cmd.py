"""O subcomando que confere a biblioteca que um pedido liga."""

import argparse
import sys
from pathlib import Path

from riscv_tools import multilib
from riscv_tools.app_api.envelope import ApiError, Problem, Reply, run
from riscv_tools.cli.common import project_root
from riscv_tools.libs_build.image import generator_available
from riscv_tools.memory_map.core_profile import infer, legacy_to_core
from riscv_tools.multilib.report import result_data, text_report
from riscv_tools.multilib.requests import of_core

_COMMAND = "check-multilib"


def _check_options(args: argparse.Namespace) -> None:
    """Recusa uma linha de comando que pede nada ou duas coisas.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos.

    Raises
    ------
    ValueError
        A combinação de opções não é um dos modos.
    """
    pair = args.march is not None or args.mabi is not None
    platform = args.platform is not None
    everything = args.all is not None
    profile_alone = args.profile is not None and not platform
    if pair + platform + everything + profile_alone != 1:
        raise ValueError(
            "give one of: --march with --mabi, --platform, the global "
            "--profile (alone or with --platform), or --all"
        )
    if pair and (args.march is None or args.mabi is None):
        raise ValueError("--march and --mabi go together")


def single_request(args: argparse.Namespace) -> multilib.Request:
    """Lê o único pedido da linha de comando.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos.

    Returns
    -------
    multilib.Request
        O par pedido, ou o derivado do perfil ou da plataforma. Com os
        dois, o perfil substitui o da plataforma, e os extras dela ficam.
    """
    if args.march is not None:
        return multilib.Request(args.march, args.mabi, "command line")
    if args.platform is None:
        return multilib.of_profile(args.profile)
    path = project_root(args) / args.platform
    request = multilib.of_platform(path, args.platform)
    if args.profile is None:
        return request
    extras = _extras_of(path)
    return of_core(
        legacy_to_core(args.profile, extras),
        f"{args.platform} with profile {args.profile}",
    )


def _extras_of(path: Path) -> list[str]:
    """Lê os extras de uma plataforma, que um perfil mantém.

    Parameters
    ----------
    path : Path
        Um arquivo de plataforma com um bloco `core` válido.

    Returns
    -------
    list of str
        As extensões fora da especificação dos perfis.
    """
    core = multilib.core_block(path)
    return infer(core, None, check_profile=False)[1]


def _collect(
    args: argparse.Namespace,
) -> tuple[list[multilib.Request], list[str]]:
    """Lista os pedidos a conferir e os arquivos que não se leram.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos.

    Returns
    -------
    tuple of (list of multilib.Request, list of str)
        Os pedidos e as mensagens.
    """
    if args.all is None:
        return [single_request(args)], []
    roots = [Path(folder) for folder in args.all] or [project_root(args)]
    return multilib.discover(roots)


def _results(
    toolchain: multilib.Toolchain,
    requests: list[multilib.Request],
    generator: bool,
) -> list[tuple[multilib.Result, list[str]]]:
    """Confere cada par distinto uma vez.

    Parameters
    ----------
    toolchain : multilib.Toolchain
        O toolchain.
    requests : list of multilib.Request
        Os pedidos, que podem repetir um par.
    generator : bool
        Se as bibliotecas que faltam na imagem podem ser geradas.

    Returns
    -------
    list of tuple of (multilib.Result, list of str)
        Cada resultado com todas as origens do par dele.
    """
    grouped: dict[tuple[str, str], list[str]] = {}
    for request in requests:
        grouped.setdefault((request.march, request.abi), []).append(
            request.source
        )
    return [
        (
            multilib.check_request(toolchain, march, abi, generator),
            sources,
        )
        for (march, abi), sources in grouped.items()
    ]


def _check(
    args: argparse.Namespace,
) -> tuple[
    multilib.Toolchain,
    list[tuple[multilib.Result, list[str]]],
    list[str],
]:
    """Faz o trabalho do comando.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos.

    Returns
    -------
    tuple
        O toolchain, os resultados e os arquivos que não se leram.
    """
    _check_options(args)
    requests, broken = _collect(args)
    toolchain = multilib.Toolchain(
        args.gcc, args.readelf or multilib.readelf_of(args.gcc)
    )
    generator = generator_available(args.libs_build, args.gcc)
    return toolchain, _results(toolchain, requests, generator), broken


def _reply(args: argparse.Namespace) -> Reply:
    """Responde com o documento JSON do Tools.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos.

    Returns
    -------
    Reply
        Os dados quando todo pedido passa.

    Raises
    ------
    ApiError
        `check_failed`, com os achados e os dados, quando um pedido falha
        ou um arquivo não se lê.
    """
    toolchain, results, broken = _check(args)
    data = {
        "toolchain": {"gcc": args.gcc, "version": toolchain.version()},
        "requests": [result_data(*found) for found in results],
        "unreadable": broken,
    }
    problems = [
        Problem(
            found.severity,
            f"{result.march}/{result.abi}: {found.message}",
            found.code,
        )
        for result, _ in results
        for found in result.findings
    ]
    problems += [Problem("error", message, "unreadable") for message in broken]
    failed = sum(not result.ok for result, _ in results) + len(broken)
    if failed:
        raise ApiError(
            "check_failed", f"{failed} check(s) failed", problems, data
        )
    return Reply(data, tuple(problems))


def cmd_check_multilib(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-multilib`.

    Pergunta ao GCC com que variante de biblioteca cada par `-march` e
    `-mabi` é ligado, lê o que os objetos dessas bibliotecas registram e
    falha quando eles não atendem o pedido.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.march, args.mabi, args.platform,
        args.profile, args.all, args.root, args.gcc, args.readelf e
        args.json.

    Returns
    -------
    None
        Imprime o relatório e sai com status 1 quando uma conferência
        falha.
    """
    if args.json:
        run(_COMMAND, lambda: _reply(args))
    try:
        _, results, broken = _check(args)
    except (ValueError, OSError, RuntimeError) as error:
        sys.exit(f"{_COMMAND}: {error}")
    print(text_report(results))
    for message in broken:
        print(f"error: [unreadable] {message}", file=sys.stderr)
    if broken or not all(result.ok for result, _ in results):
        sys.exit(1)
