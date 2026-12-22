"""Os subcomandos `run` e `sim` e os filtros de teste deles."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from riscv_tools import (
    bin_to_image,
    boot_memory,
    orchestrator,
    sim_runner,
)
from riscv_tools.cli.common import (
    jtag_link,
    load_manifest,
    start_real_run,
    start_run,
)
from riscv_tools.cli.spike_cmd import print_run_summary
from riscv_tools.cli.test_names import split_test_name_groups
from riscv_tools.config_schema import IsaSection, raw_section, view
from riscv_tools.config_views import BootSource, BootWords, BuildDir
from riscv_tools.orchestrator.context import RunContext, SuiteOptions


def _check_filter_names(
    filters: tuple[tuple[str, list[str] | None, list[str]], ...],
    by_name: dict[str, dict[str, Any]],
    manifest_path: Path,
) -> None:
    """Sai com status 1 num filtro de nome vazio ou desconhecido.

    Parameters
    ----------
    filters : tuple of (str, list of str or None, list of str)
        De cada opção, a flag, os valores crus e os nomes expandidos.
    by_name : dict of {str: dict of {str: Any}}
        As entradas do manifest por nome.
    manifest_path : Path
        Caminho usado nas mensagens de erro.
    """
    for option, groups, names in filters:
        if groups and not names:
            print(f"{option} requires at least one test name", file=sys.stderr)
            sys.exit(1)
        missing = [name for name in names if name not in by_name]
        if missing:
            print(
                f"{option} names not found in {manifest_path}: "
                f"{', '.join(missing)}",
                file=sys.stderr,
            )
            sys.exit(1)


def filter_manifest(
    manifest: list[dict[str, Any]],
    manifest_path: Path,
    only_groups: list[str] | None,
    exclude_groups: list[str] | None,
) -> list[dict[str, Any]]:
    """Escolhe as entradas do manifest pelos filtros de nome.

    ``--only`` escolhe um subconjunto explícito e ordenado, e sem ele a
    ordem do manifest é mantida. ``--exclude`` é aplicado a esse
    resultado, então vence quando os dois nomeiam o mesmo teste. Nomes
    desconhecidos e uma escolha final vazia são erros, de modo que uma
    exclusão mal escrita nunca roda em silêncio o teste que ela queria
    tirar.

    Parameters
    ----------
    manifest : list of dict of {str: Any}
        As entradas originais do manifest.
    manifest_path : Path
        Caminho usado nas mensagens de erro.
    only_groups : list of str, optional
        Valores repetíveis e separados por vírgula de ``--only``.
    exclude_groups : list of str, optional
        Valores repetíveis e separados por vírgula de ``--exclude``.

    Returns
    -------
    list of dict of {str: Any}
        O manifest filtrado, não vazio.
    """
    by_name = {entry["name"]: entry for entry in manifest}
    only_names = split_test_name_groups(only_groups)
    exclude_names = split_test_name_groups(exclude_groups)

    _check_filter_names(
        (
            ("--only", only_groups, only_names),
            ("--exclude", exclude_groups, exclude_names),
        ),
        by_name,
        manifest_path,
    )

    selected = (
        [by_name[name] for name in only_names]
        if only_names
        else list(manifest)
    )
    excluded = set(exclude_names)
    selected = [entry for entry in selected if entry["name"] not in excluded]
    if not selected:
        print(
            f"No tests selected from {manifest_path}; check --only/--exclude",
            file=sys.stderr,
        )
        sys.exit(1)
    return selected


def _select_run_manifest(
    cfg: dict[str, Any],
    args: argparse.Namespace,
    manifest: list[dict[str, Any]],
    manifest_path: Path,
) -> list[dict[str, Any]]:
    """Escolhe as entradas que o `riscv-tools run` deve rodar.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, da qual usa
        orchestrator.interactive.
    args : argparse.Namespace
        Argumentos lidos. Usa os opcionais args.only e args.exclude.
    manifest : list of dict of {str: Any}
        Todas as entradas do manifest.
    manifest_path : Path
        Caminho usado nas mensagens de erro.

    Returns
    -------
    list of dict of {str: Any}
        A escolha, não vazia.
    """
    # Programas que esperam um host conversar com eles (um monitor) só
    # estourariam o tempo numa suíte, e rodam quando o --only os pede.
    interactive = set(cfg.get("orchestrator", {}).get("interactive", []))
    if not getattr(args, "only", None) and interactive:
        manifest = [
            entry for entry in manifest if entry["name"] not in interactive
        ]
    return filter_manifest(
        manifest,
        manifest_path,
        getattr(args, "only", []),
        getattr(args, "exclude", []),
    )


def _load_progress(
    results_path: Path, requested_names: set[str]
) -> dict[str, bool]:
    """Carrega os resultados que uma execução parada deixou.

    Parameters
    ----------
    results_path : Path
        O run_progress.json de uma execução anterior, se houver.
    requested_names : set of str
        Os testes desta execução. Os outros são descartados.

    Returns
    -------
    dict of {str: bool}
        Os testes já concluídos, vazio sem o arquivo.
    """
    if not results_path.is_file():
        return {}
    done = {
        name: ok
        for name, ok in json.loads(results_path.read_text()).items()
        if name in requested_names
    }
    if done:
        print(
            f"Resuming from {results_path}; {len(done)} "
            f"already-completed test(s) will be skipped"
        )
    return done


def cmd_run(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools run`.

    Roda a suíte no hardware real a partir de um manifest.json, o
    manifest inteiro ou um subconjunto escolhido com --only/--exclude.
    Para cedo (sem lançar erro) quando um teste esbarra numa falha de
    JTAG que nenhuma nova tentativa conserta. O progresso é salvo em
    <build_dir>/real/run_progress.json, então rodar o mesmo comando de
    novo depois de consertar a placa continua de onde parou. Tudo o que
    imprime também vai para <run_log.logs_dir>/real/latest.log, e o log
    anterior é arquivado.

    Parameters
    ----------
    args : argparse.Namespace
        Opções lidas do `run`, com config, root, manifest (padrão
        <build_dir>/real/manifest.json), only e exclude (nomes de
        teste), skip_reconfigure, skip_recompile e wait_for_hardware
        (espera a placa em vez de sair com status 2).

    Returns
    -------
    None
        Imprime um resumo PASS/FAIL quando a suíte termina. Cada linha
        mostra também a linguagem da fonte ("C"/"ASM"), o tipo
        ("unit"/"memory") e, nos testes memory, se o golden.json veio do
        Spike nesta mesma compilação (um teste .c, veja
        cli.generate_c_golden) ou está versionado no repositório (um
        teste .S). Apaga o run_progress.json, porque não sobra o que
        continuar. Sai com status 1 se o manifest falta, se
        --only/--exclude nomeia um teste que não está nele ou não
        escolhe nenhum, ou se algum teste concluído falhou. Sai com
        status 2 se a suíte parou cedo para intervenção humana (nesse
        caso o run_progress.json fica, para uma nova execução achá-lo).
    """
    cfg, root, build_dir, manifest_path, manifest = start_real_run(
        args, "real"
    )
    # Guardado à parte do `manifest`, que é filtrado abaixo (pelo --only
    # e depois pelo que já está em results_so_far). O resumo do fim
    # ainda precisa do kind e do golden de todo teste pedido, inclusive
    # dos que esta execução nunca tocou.
    manifest_by_name = {entry["name"]: entry for entry in manifest}

    manifest = _select_run_manifest(cfg, args, manifest, manifest_path)
    requested_names = {entry["name"] for entry in manifest}
    results_path = build_dir / "run_progress.json"
    results_so_far = _load_progress(results_path, requested_names)
    manifest = [e for e in manifest if e["name"] not in results_so_far]

    link = jtag_link(cfg)
    print(f"JTAG hardware: {link.hardware_name}")

    durations: dict[str, float] = {}
    if not manifest:
        # Cada teste pedido já estava em results_so_far.
        results = results_so_far
    else:
        results = orchestrator.run_suite(
            RunContext(
                cfg=cfg,
                link=link,
                build_dir=build_dir,
                root=root,
                project_dir=root / cfg["quartus"]["project_dir"],
            ),
            manifest,
            SuiteOptions(
                reconfigure=not args.skip_reconfigure,
                results_path=results_path,
                results_so_far=results_so_far,
                wait_for_hardware=args.wait_for_hardware,
                durations=durations,
                skip_recompile=args.skip_recompile,
            ),
        )

    print_run_summary(results, manifest_by_name, durations, root, build_dir)

    if len(results) < len(requested_names):
        print(
            f"\nStopped early: {len(results)}/{len(requested_names)} test(s) "
            f"done. Re-run this exact command after fixing the board to "
            "resume."
        )
        sys.exit(2)

    results_path.unlink(missing_ok=True)
    if not all(results.values()):
        sys.exit(1)


def cmd_sim(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools sim`.

    Roda a suíte de simulação no cocotb/GHDL a partir de um
    manifest.json, todas as entradas por padrão ou um subconjunto
    escolhido com --only/--exclude. Tudo o que imprime, inclusive saída
    do GHDL e do cocotb, também vai para
    <run_log.logs_dir>/sim/latest.log, e o log anterior é arquivado.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos. Usa args.config, args.root, args.manifest
        (padrão <build_dir>/sim/manifest.json), args.only e args.exclude
        (filtros de nome de teste repetíveis e separados por vírgula).

    Returns
    -------
    None
        Imprime um resumo PASS/FAIL. Sai com status 1 se o manifest
        falta, um filtro nomeia um teste desconhecido, nenhum teste
        resta escolhido ou algum teste falhou.
    """
    cfg, root = start_run(args, "sim")
    build_dir = root / view(cfg, "paths", BuildDir).build_dir / "sim"
    # sim.image "mif" simula as mesmas imagens que o hardware carrega,
    # que o `compile --emit mif` escreve (e lista) em build/real.
    use_mif = cfg["sim"]["image"] == "mif"
    manifest_dir = (
        root
        / view(cfg, "paths", BuildDir).build_dir
        / ("real" if use_mif else "sim")
    )
    manifest_path, manifest = load_manifest(
        args, manifest_dir, "mif" if use_mif else "hex"
    )
    manifest = filter_manifest(
        manifest,
        manifest_path,
        getattr(args, "only", []),
        getattr(args, "exclude", []),
    )

    # Construída UMA vez por execução e reusada em toda entrada do
    # manifest (veja boot_memory.build_boot_memory e o parâmetro
    # boot_memory_hex_path de sim_runner.run_suite). Só faz sentido num
    # projeto cujo toplevel de simulação divide BOOT_MEMORY e memória de
    # instruções (paths.boot_memory definido), senão é pulada.
    boot_memory_hex_path = None
    boot_memory_mif_path = None
    if view(cfg, "paths", BootSource).boot_memory:
        boot_memory_dir = build_dir / "boot_memory"
        boot_memory_hex_path = boot_memory.build_boot_memory(
            raw_section(cfg, "toolchain"),
            raw_section(cfg, "paths"),
            root,
            boot_memory_dir,
            boot_memory.BootMemoryOptions(
                hex_format=cfg["sim"]["hex_format"],
                base=view(cfg, "isa", IsaSection).base,
            ),
        )
        if use_mif:
            boot_memory_mif_path = boot_memory_dir / "boot_memory.mif"
            bin_to_image.bin_to_mif(
                boot_memory_dir / "boot_memory.bin",
                boot_memory_mif_path,
                depth=view(cfg, "memory", BootWords).boot_memory_words,
            )

    results = sim_runner.run_suite(
        cfg,
        manifest,
        root,
        build_dir / "sim_work",
        boot_memory_hex_path=boot_memory_hex_path,
        boot_memory_mif_path=boot_memory_mif_path,
    )

    print("\n=== Summary ===")
    for name, ok in results.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not all(results.values()):
        sys.exit(1)
