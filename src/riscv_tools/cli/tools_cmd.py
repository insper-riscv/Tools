"""Os subcomandos que só leem arquivos ou rodam ferramentas."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from riscv_tools import (
    board_check,
    memory_map,
    path_check,
    profiles,
    vhdl_sort,
)
from riscv_tools import timing_paths as timing_paths_mod
from riscv_tools.board_schema import SchemaError, read_platform_video
from riscv_tools.cli.common import overrides_from, platform_file, project_root
from riscv_tools.run_overrides import RunOverrides
from riscv_tools.settings import load_config


def cmd_vhdl_sort(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools vhdl-sort`.

    Imprime args.files reordenados para que as dependências de entidade
    e pacote de cada arquivo venham antes, para a análise do GHDL ou o
    `$(shell ...)` de um Makefile. Não precisa da configuração do
    projeto.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.files.

    Returns
    -------
    None
        Imprime os caminhos reordenados, separados por espaço.
    """
    ordered = vhdl_sort.topo_sort([Path(f) for f in args.files])
    print(" ".join(str(f) for f in ordered))


def cmd_check_paths(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-paths`.

    Falha quando um caminho de arquivo listado na configuração do
    projeto não existe (veja path_check.check_paths). Não mexe em
    args.config, pois o manifesto lista as referências a ler.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.manifest e args.root.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 em qualquer problema.
    """
    root = project_root(args)
    manifest = Path(args.manifest)
    if not manifest.is_absolute():
        manifest = root / manifest
    count, problems = path_check.check_paths(manifest, root)
    if problems:
        for problem in problems:
            print(f"PATH {problem}", file=sys.stderr)
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        sys.exit(1)
    print(f"paths OK: {count} paths from {manifest.name}")


def cmd_profiles(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools profiles`.

    Imprime toda combinação válida das extensões de uma especificação de
    perfil (veja profiles.expand). Não mexe em args.config, pois a
    especificação lista as extensões e as regras entre elas.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.spec e args.format.

    Returns
    -------
    None
        Imprime uma linha por perfil ou uma lista JSON.
    """
    spec = profiles.load_spec(Path(args.spec))
    if args.sample is None:
        found = profiles.expand(spec)
    else:
        found = profiles.sample(spec, args.sample)
    formatters = {"json": _profiles_json, "generics": _profiles_generics}
    for line in formatters.get(args.format, _profiles_names)(found):
        print(line)


def _profiles_json(found: list[profiles.Profile]) -> list[str]:
    """Formata os perfis como uma lista JSON.

    Parameters
    ----------
    found : list of Profile
        Os perfis.

    Returns
    -------
    list of str
        Uma linha com o texto JSON.
    """
    return [
        json.dumps(
            [
                {
                    "name": p.name,
                    "extensions": list(p.extensions),
                    "generics": dict(p.generics),
                }
                for p in found
            ],
            indent=2,
        )
    ]


def _profiles_generics(found: list[profiles.Profile]) -> list[str]:
    """Formata cada perfil como nome e flags `-g` do GHDL.

    Parameters
    ----------
    found : list of Profile
        Os perfis.

    Returns
    -------
    list of str
        Uma linha por perfil.
    """
    return [
        f"{p.name} "
        + " ".join(f"-g{k}={str(v).lower()}" for k, v in p.generics.items())
        for p in found
    ]


def _profiles_names(found: list[profiles.Profile]) -> list[str]:
    """Formata os perfis como um nome por linha.

    Parameters
    ----------
    found : list of Profile
        Os perfis.

    Returns
    -------
    list of str
        Uma linha por perfil.
    """
    return [p.name for p in found]


def cmd_check_memory_map(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools check-memory-map`.

    Confere toda cópia do mapa de memória de uma plataforma com o YAML
    dela (veja memory_map.check_memory_map). Não mexe em args.config,
    pois o arquivo de plataforma lista as cópias a ler.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.platform, args.root,
        args.accept_inferred_pins e args.require_optional_checks.

    Returns
    -------
    None
        Imprime o resultado, nomeando cada conferência opcional pulada
        porque o arquivo dela não existe, e sai com status 1 em qualquer
        desacordo.
    """
    root = project_root(args)
    platform = platform_file(args, root)
    count, problems = memory_map.check_memory_map(
        platform,
        root,
        require_optional=args.require_optional_checks,
        overrides=overrides_from(args),
    )
    findings = board_check.check_platform_file(
        platform, root, accept_inferred_pins=args.accept_inferred_pins
    )
    errors = [f for f in findings if f.level == "E"]
    for problem in problems:
        print(f"MISMATCH {problem}", file=sys.stderr)
    for finding in findings:
        print(f"BOARD {finding.rule} {finding}", file=sys.stderr)
    if problems or errors:
        total = len(problems) + len(errors)
        print(f"{total} disagreement(s)", file=sys.stderr)
        sys.exit(1)
    _report_passed(platform, root, count, overrides_from(args))


def _report_passed(
    platform: Path, root: Path, count: int, overrides: RunOverrides
) -> None:
    """Diz quantas conferências rodaram e nomeia as puladas."""
    skipped = (
        memory_map.skipped_checks(platform, root, overrides) if count else []
    )
    for check in skipped:
        print(f"SKIPPED {check}", file=sys.stderr)
    note = (
        f", {len(skipped)} skipped (optional file not found)"
        if skipped
        else ""
    )
    ran = count - len(skipped)
    print(f"memory map OK: {ran} checks against {platform.name}{note}")


def cmd_generate_memory_map(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools generate-memory-map`.

    Escreve os arquivos que o YAML da plataforma pede em `generate` (as
    flags do linker, o linker script da memória de boot e o pacote VHDL
    do mapa), ou com `--check` só os compara com o que está no disco.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.platform, args.check e args.root.

    Returns
    -------
    None
        Imprime o resultado e sai com status 1 quando um arquivo está
        desatualizado no `--check` ou o mapa é incoerente.
    """
    root = project_root(args)
    platform = Path(args.platform)
    if not platform.is_absolute():
        platform = root / platform
    try:
        loaded = _load_checked(platform, overrides_from(args))
        for note in memory_map.memory_notes(loaded):
            print(f"NOTE {note}", file=sys.stderr)
        if args.check:
            count, problems = memory_map.check_all(
                platform, root, overrides_from(args)
            )
            if problems:
                for problem in problems:
                    print(f"MISMATCH {problem}", file=sys.stderr)
                sys.exit(1)
            print(f"generated files OK: {count} from {platform.name}")
            return
        written = memory_map.write_all(platform, root, overrides_from(args))
    except ValueError as error:
        print(f"ERROR {error}", file=sys.stderr)
        sys.exit(1)
    for path in written:
        print(f"generated: {path.relative_to(root)}")


def _load_checked(platform: Path, overrides: RunOverrides) -> dict[str, Any]:
    """Carrega um `platform.yaml` e confere o pedido `io.video` dele.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.

    Returns
    -------
    dict of {str: Any}
        A plataforma.

    Raises
    ------
    ValueError
        Se o arquivo não é válido ou o pedido de vídeo está errado.
    """
    loaded = memory_map.load_platform(platform, overrides)
    try:
        read_platform_video(loaded)
    except SchemaError as bad:
        raise ValueError(str(bad)) from bad
    return loaded


def cmd_timing_paths(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools timing-paths`.

    Roda o Timing Analyzer no projeto compilado e imprime os piores
    caminhos de setup de cada domínio de relógio, com os bits de um
    registrador dobrados numa linha.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com args.config, args.root, args.npaths,
        args.model e args.out (arquivo opcional para a tabela).

    Returns
    -------
    None
        Imprime a tabela e a escreve em args.out quando dado.
    """
    cfg = load_config(args.config, overrides_from(args))
    root = project_root(args)
    paths = timing_paths_mod.run_timing_paths(
        root / cfg["quartus"]["project_dir"],
        cfg["quartus"]["project_name"],
        args.npaths,
        args.model,
    )
    table = timing_paths_mod.format_table(timing_paths_mod.group_paths(paths))
    if args.out:
        Path(args.out).write_text(table, encoding="utf-8")
    print(table, end="")
