"""O subcomando `spike-run`."""

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from riscv_tools import (
    spike_run,
)
from riscv_tools.cli.common import start_real_run
from riscv_tools.cli.discovery import discover_tests
from riscv_tools.cli.project import spike_elf
from riscv_tools.cli.toolchain import spike_target
from riscv_tools.compiler.headers import header_timeout_s
from riscv_tools.config_schema import view
from riscv_tools.config_views import SpikeTools


def _entry_detail(entry: dict[str, Any], root: Path, build_dir: Path) -> str:
    """Descreve uma entrada como ``lang, kind[, golden: ...]``."""
    kind = entry.get("kind", "?")
    detail = f"{entry.get('lang', '?')}, {kind}"
    if kind != "memory" or "golden" not in entry:
        return detail
    # A mesma distinção entre o build/real/<name>.golden.json passageiro
    # do generate_c_golden e o <test_dir>/golden.json versionado de um
    # teste asm, conforme onde o caminho do golden deste teste resolve.
    golden_path = root / entry["golden"]
    origin = "spike" if golden_path.is_relative_to(build_dir) else "checked-in"
    return f"{detail}, golden: {origin}"


def print_run_summary(
    results: dict[str, bool],
    manifest_by_name: dict[str, dict[str, Any]],
    durations: dict[str, float],
    root: Path,
    build_dir: Path,
) -> None:
    """Imprime a tabela final do cmd_run.

    Cada linha é ``PASS/FAIL  name  [lang, kind, golden: ..., Ns]``.
    """
    print("\n=== Summary ===")
    name_width = max((len(name) for name in results), default=0)
    for name, ok in results.items():
        detail = _entry_detail(manifest_by_name.get(name, {}), root, build_dir)
        if name in durations:
            detail = f"{detail}, {durations[name]:.1f}s"
        print(
            f"  {'PASS' if ok else 'FAIL'}  {name:<{name_width}}  [{detail}]"
        )


def _wanted_names(
    only: str | None,
    by_name: dict[str, dict[str, Any]],
    manifest_path: Path,
) -> list[str]:
    """Resolve os testes que o `spike-run` deve rodar.

    Parameters
    ----------
    only : str or None
        Nomes de teste separados por vírgula, ou None/vazio para todos.
    by_name : dict of {str: dict of {str: Any}}
        As entradas do manifest por nome.
    manifest_path : Path
        Caminho usado nas mensagens de erro.

    Returns
    -------
    list of str
        Os nomes a rodar. Sai com status 1 num nome desconhecido.
    """
    wanted = [n for n in (only or "").split(",") if n] or list(by_name)
    unknown = [n for n in wanted if n not in by_name]
    if unknown:
        print(f"not in {manifest_path}: {', '.join(unknown)}", file=sys.stderr)
        sys.exit(1)
    return wanted


def _print_failure_output(result: spike_run.SpikeRunResult) -> None:
    """Imprime a saída do Spike de uma execução que falhou.

    Parameters
    ----------
    result : spike_run.SpikeRunResult
        O desfecho da execução.
    """
    if not result.passed and result.output:
        print(result.output.rstrip())


def _timeout_s(source: Path, default_s: float) -> float:
    """Dá os segundos que o Spike pode rodar um teste.

    Parameters
    ----------
    source : Path
        A fonte do teste.
    default_s : float
        emulator.timeout_s, para uma fonte sem `RV32_TIMEOUT_S`.

    Returns
    -------
    float
        Os segundos do cabeçalho ou default_s.
    """
    own = header_timeout_s(source.read_text(encoding="utf-8"))
    return default_s if own is None else own


def _spike_run_all(
    cfg: dict[str, Any],
    root: Path,
    build_dir: Path,
    by_name: dict[str, dict[str, Any]],
    wanted: list[str],
) -> tuple[dict[str, bool], dict[str, float]]:
    """Roda os testes pedidos no Spike e mede o tempo de cada um.

    Parameters
    ----------
    cfg : dict of {str: Any}
        O config.yaml carregado.
    root : Path
        A raiz do projeto que consome.
    build_dir : Path
        O diretório de construção real (guarda os ELFs).
    by_name : dict of {str: dict of {str: Any}}
        As entradas do manifest por nome de teste.
    wanted : list of str
        Os nomes a rodar, em ordem.

    Returns
    -------
    tuple of dict
        Se cada teste passou e quanto cada um levou em segundos.
    """
    sources = {src.parent.name: src for src in discover_tests(root, cfg)}
    emulator = view(cfg, "emulator", SpikeTools)
    results: dict[str, bool] = {}
    durations: dict[str, float] = {}
    for name in wanted:
        entry = by_name[name]
        print(f"Running {name} under Spike ...")
        started = time.monotonic()
        result = spike_run.run_elf(
            spike_target(cfg, entry["march"], emulator.entry_symbol),
            spike_elf(cfg, name, build_dir, root, sources[name]),
            # O `timeout_s` do manifest é o limite da placa e não vale
            # aqui.
            timeout_s=_timeout_s(sources[name], emulator.timeout_s),
        )
        durations[name] = time.monotonic() - started
        results[name] = result.passed
        _print_failure_output(result)
    return results, durations


def cmd_spike_run(args: argparse.Namespace) -> None:
    """Implementa `riscv-tools spike-run`.

    Roda até o fim no Spike cada teste de um manifest compilado e relata
    PASS/FAIL pelo veredito HTIF que o teste escreve em tohost, sem
    tocar em hardware nem simulador. Tudo o que imprime também vai para
    <run_log.logs_dir>/spike/latest.log.

    Parameters
    ----------
    args : argparse.Namespace
        Argumentos lidos, com args.config, args.root, args.manifest
        (padrão <build_dir>/real/manifest.json) e args.only (nomes de
        teste separados por vírgula, padrão todos).

    Returns
    -------
    None
        Imprime um resumo PASS/FAIL. Sai com status 1 se o manifest
        falta, um teste pedido não está nele ou algum teste falhou.
    """
    cfg, root, build_dir, manifest_path, manifest = start_real_run(
        args, "spike"
    )
    by_name = {entry["name"]: entry for entry in manifest}
    wanted = _wanted_names(args.only, by_name, manifest_path)

    results, durations = _spike_run_all(cfg, root, build_dir, by_name, wanted)

    print_run_summary(results, by_name, durations, root, build_dir)
    if not all(results.values()):
        sys.exit(1)
