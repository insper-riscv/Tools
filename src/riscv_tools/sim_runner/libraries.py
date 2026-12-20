"""Analisa bibliotecas extras e expande os caminhos de uma simulação."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from riscv_tools.process import NO_LIMIT, run_tool


def expand_env(text: str) -> str:
    """Substitui `$VAR` e `${VAR}` no texto pelo ambiente.

    Parameters
    ----------
    text : str
        Um caminho ou modelo do config.

    Returns
    -------
    str
        text com todas as variáveis substituídas.

    Raises
    ------
    SystemExit
        Uma variável não está definida, e a mensagem a nomeia: senão o
        GHDL acusaria um arquivo que não acha, longe da causa.
    """
    expanded = os.path.expandvars(text)
    unset = sorted(set(re.findall(r"\$\{?(\w+)\}?", expanded)))
    if unset:
        raise SystemExit(
            f"{text!r} uses an environment variable that is not set: "
            f"{', '.join(unset)}"
        )
    return expanded


def build_libraries(
    libraries: dict[str, list[str]],
    ghdl_std: str,
    ghdl_flags: list[str],
    libraries_dir: Path,
) -> None:
    """Analisa cada biblioteca VHDL em libraries_dir, uma vez por suíte.

    O cocotb_tools.runner constrói todas as fontes numa única
    biblioteca, então uma biblioteca que o design instancia pelo nome
    (por exemplo altera_mf) é analisada aqui antes e depois achada com
    `-P<libraries_dir>`, em vez de uma vez por teste: só a altera_mf tem
    50 mil linhas.

    Parameters
    ----------
    libraries : dict of {str: list of str}
        {nome da biblioteca: arquivos fonte, em ordem de dependência},
        com caminhos absolutos, porque o GHDL roda em libraries_dir.
    ghdl_std : str
        Valor de `--std=` do GHDL.
    ghdl_flags : list of str
        Argumentos extras do GHDL (sim.ghdl_flags).
    libraries_dir : Path
        Diretório para onde vão as bibliotecas analisadas (criado, e
        antes esvaziado para que não sobrem unidades de uma execução
        anterior).
    """
    if libraries_dir.exists():
        shutil.rmtree(libraries_dir)
    libraries_dir.mkdir(parents=True)

    for name, sources in libraries.items():
        print(f"Analyzing library {name} ({len(sources)} file(s))")
        run_tool(
            [
                "ghdl",
                "-a",
                f"--std={ghdl_std}",
                f"--work={name}",
                *ghdl_flags,
                *sources,
            ],
            cwd=libraries_dir,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=NO_LIMIT,
        )


def extend_python_path(root: Path, entries: list[str]) -> None:
    """Põe diretórios no caminho de busca de módulos, antes dos demais.

    O módulo de teste da simulação é importado por um subprocesso do
    cocotb que herda o `sys.path` deste processo, então um módulo só é
    achado se o diretório dele estiver lá.

    Parameters
    ----------
    root : Path
        A raiz do projeto, contra a qual as entradas relativas são
        resolvidas.
    entries : list of str
        Diretórios, relativos a `root` (ou absolutos). Os que já estão
        no caminho ficam onde estão.

    Returns
    -------
    None
        Insere em `sys.path`.
    """
    for entry in entries:
        path = str((root / entry).resolve())
        if path not in sys.path:
            sys.path.insert(0, path)
