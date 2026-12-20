"""Roda o VSG sobre os arquivos VHDL de um repositório.

A configuração (`vsg.yaml`), a camada da placa (`vsg-board.yaml`) e as
regras locais são dados deste pacote. O VSG roda no ambiente do
`riscv-tools`, uma vez para as fontes e outra para os top-levels da
placa, que pulam as regras de nomes.
"""

import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.process import NO_LIMIT, allow_only, run_tool
from riscv_tools.vhdl_style.files import select_files, vhdl_files

_HERE = Path(__file__).parent
CONFIG = _HERE / "vsg.yaml"
BOARD_CONFIG = _HERE / "vsg-board.yaml"
LOCAL_RULES = _HERE / "local_rules"
_ENTRY = "from vsg.__main__ import main; main()"

# O que o gate do CI exige hoje, as checagens que o antigo parser do
# `check-vhdl-style` fazia; `--full` roda todas as regras do `vsg.yaml`.
GATE_RULES = (
    "header_900",
    "library_900",
    "component_900",
    "port_map_900",
    "docstring_900",
    "port_600",
    "port_601",
    "port_602",
    "constant_004",
    "type_600",
    "subtype_600",
    "instantiation_601",
    "process_036",
)


@dataclass(frozen=True)
class Selection:
    """O que quem chama muda numa execução do VSG.

    Attributes
    ----------
    files : Sequence of str or None
        Os arquivos entre os quais escolher, relativos à raiz; None para
        os que `vhdl_files` lista. As exclusões de `tree.vhdl_style`
        valem nos dois casos.
    config : Path
        O `vsg.yaml` da execução.
    board_config : Path
        A camada para os top-levels da placa.
    arguments : Sequence of str
        Argumentos acrescentados à linha de comando do VSG.
    """

    files: Sequence[str] | None = None
    config: Path = CONFIG
    board_config: Path = BOARD_CONFIG
    arguments: Sequence[str] = ()


def _load(path: Path) -> dict[str, Any]:
    """Lê um arquivo YAML num mapa.

    Parameters
    ----------
    path : Path
        O arquivo.

    Returns
    -------
    dict of str to Any
        O conteúdo do arquivo.
    """
    return cast("dict[str, Any]", yaml.safe_load(path.read_text("utf-8")))


def _gate_config(base: dict[str, Any]) -> dict[str, Any]:
    """Deixa habilitadas na configuração só as regras do gate.

    Parameters
    ----------
    base : dict of str to Any
        O conteúdo do `vsg.yaml`.

    Returns
    -------
    dict of str to Any
        A mesma configuração com todas as regras desabilitadas, menos as
        de `GATE_RULES`, que mantêm as opções.
    """
    rules = cast("dict[str, Any]", base["rule"])
    rules["global"]["disable"] = True
    for name, options in rules.items():
        if name != "global" and name not in GATE_RULES:
            options["disable"] = True
    for name in GATE_RULES:
        rules.setdefault(name, {})["disable"] = False
    return base


def _write_config(
    full: bool, board: bool, folder: Path, selection: Selection
) -> Path:
    """Escreve a configuração de uma execução num arquivo temporário.

    Parameters
    ----------
    full : bool
        True para todas as regras do `vsg.yaml`, False para as do gate.
    board : bool
        True para desligar as regras de nomes, para a placa.
    folder : Path
        A pasta que guarda o arquivo.
    selection : Selection
        Os arquivos de configuração da execução.

    Returns
    -------
    Path
        O arquivo, para dar ao `vsg -c`.
    """
    config = _load(selection.config)
    if not full:
        config = _gate_config(config)
    if board:
        cast("dict[str, Any]", config["rule"]).update(
            _load(selection.board_config)["rule"]
        )
    path = folder / f"vsg-{'board' if board else 'src'}.yaml"
    path.write_text(yaml.safe_dump(config, allow_unicode=True), "utf-8")
    return path


def _run_group(
    root: Path,
    config: Path,
    files: list[str],
    options: Sequence[str],
) -> subprocess.CompletedProcess[str]:
    """Roda o VSG sobre uma lista de arquivos.

    Parameters
    ----------
    root : Path
        A raiz do repositório, onde o VSG roda.
    config : Path
        O arquivo de configuração.
    files : list of str
        Os arquivos, relativos à raiz.
    options : Sequence of str
        O formato do `-of` e os argumentos que quem chama acrescenta.

    Returns
    -------
    subprocess.CompletedProcess of str
        O processo terminado, com a saída capturada.
    """
    command = [
        sys.executable,
        "-c",
        _ENTRY,
        "-c",
        str(config),
        "-lr",
        str(LOCAL_RULES),
        "-ap",
        *options,
        "-f",
        *files,
    ]
    return run_tool(
        command,
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        allowed=allow_only(command[0]),
        timeout=NO_LIMIT,
    )


def run_vsg(
    root: Path,
    full: bool = False,
    output_format: str = "vsg",
    selection: Selection | None = None,
) -> tuple[int, str]:
    """Roda o VSG sobre os arquivos VHDL de um repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    full : bool, optional
        True para aplicar todas as regras do `vsg.yaml`, False para as
        regras que o gate do CI exige hoje; por padrão False.
    output_format : str, optional
        O formato do `-of` do VSG, por padrão `vsg`.
    selection : Selection or None, optional
        Os arquivos e a configuração de outro chamador; por padrão, os
        do `check-vhdl-style`.

    Returns
    -------
    tuple of int and str
        O status (0 quando nenhum arquivo tem violação) e a saída do
        VSG.
    """
    chosen = selection or Selection()
    options = ["-of", output_format, *chosen.arguments]
    status = 0
    output: list[str] = []
    with tempfile.TemporaryDirectory() as scratch:
        for board in (False, True):
            files = (
                vhdl_files(root, board)
                if chosen.files is None
                else select_files(root, chosen.files, board)
            )
            if not files:
                continue
            config = _write_config(full, board, Path(scratch), chosen)
            done = _run_group(root, config, files, options)
            status = status or done.returncode
            output.append(done.stdout + done.stderr)
    return status, "".join(output)
