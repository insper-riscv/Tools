"""Verifica se um projeto tem o necessário para compilar e programar."""

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.catalog_location import boards_folder
from riscv_tools.mapping_access import subdict
from riscv_tools.process import (
    ToolRefusedError,
    ToolTimeoutError,
    run_tool,
)
from riscv_tools.project.manifest import Manifest

TOOLS = ("quartus_sh", "quartus_pgm", "jtagconfig")
JTAG_TIMEOUT_S = 20
Which = Callable[[str], str | None]
Probe = Callable[[], str]


@dataclass(frozen=True)
class Check:
    """O resultado de uma verificação.

    Parameters
    ----------
    name : str
        O que foi verificado.
    ok : bool
        Se passou.
    detail : str
        O que foi encontrado, ou o que fazer a respeito.
    required : bool
        Se uma falha faz o `project doctor` falhar.
    """

    name: str
    ok: bool
    detail: str
    required: bool = True


def probe_jtag() -> str:
    """Pergunta ao `jtagconfig` quais cabos e chips ele enxerga.

    Returns
    -------
    str
        O texto que o `jtagconfig` imprimiu, ou por que ele não rodou.
    """
    try:
        done = run_tool(
            ["jtagconfig"],
            check=False,
            capture_output=True,
            text=True,
            timeout=JTAG_TIMEOUT_S,
        )
    except (OSError, ToolRefusedError, ToolTimeoutError) as error:
        return f"jtagconfig did not run: {error}"
    return (done.stdout + done.stderr).strip()


def _compiles_programs(platform: Path) -> bool:
    """Diz se uma plataforma precisa de um `config.yaml`.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.

    Returns
    -------
    bool
        False só para um projeto de hardware, cuja seção `generate` não
        grava o `specs` de um linker.
    """
    if not platform.is_file():
        return True
    data: Any = yaml.safe_load(platform.read_text(encoding="utf-8"))
    generate: Any = (
        cast("dict[str, Any]", data).get("generate")
        if isinstance(data, dict)
        else None
    )
    return not isinstance(generate, dict) or "specs" in generate


def check_files(project: Path, manifest: Manifest) -> list[Check]:
    """Verifica os arquivos da plataforma.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.

    Returns
    -------
    list of Check
        Uma verificação por arquivo que os comandos leem.
    """
    repo = manifest.repo_path(project)
    names = ["platform.yaml"]
    if _compiles_programs(repo / manifest.platform / "platform.yaml"):
        names.append("config.yaml")
    return [
        Check(
            f"{manifest.platform}/{name}",
            (repo / manifest.platform / name).is_file(),
            "found"
            if (repo / manifest.platform / name).is_file()
            else "missing; create the project again",
        )
        for name in names
    ]


def check_quartus(which: Which | None = None) -> list[Check]:
    """Verifica se as ferramentas do Quartus estão no PATH.

    Parameters
    ----------
    which : Callable, optional
        Acha um programa no PATH; substituído nos testes.

    Returns
    -------
    list of Check
        Uma verificação por ferramenta.
    """
    find = which or shutil.which
    return [
        Check(
            tool,
            find(tool) is not None,
            find(tool)
            or "not on the PATH; start through ./rt with the Quartus "
            "mounted, install it in /opt/altera_lite, or point "
            "QUARTUS_ROOT and QUARTUS_VERSION at it",
        )
        for tool in TOOLS
    ]


def board_idcode(repo: Path, board: str) -> str | None:
    """Lê do catálogo o IDCODE da FPGA de uma placa.

    Parameters
    ----------
    repo : Path
        O workspace.
    board : str
        Uma placa do catálogo.

    Returns
    -------
    str or None
        O IDCODE da entrada da cadeia marcada com `fpga`, ou None quando
        o arquivo da placa não existe ou não lista nenhuma.
    """
    path = boards_folder(repo) / board / "board.yaml"
    if not path.is_file():
        return None
    data = cast(dict[str, Any], yaml.safe_load(path.read_text()) or {})
    jtag = subdict(data, "jtag")
    for entry in cast(list[dict[str, Any]], jtag.get("chain") or []):
        if entry.get("fpga"):
            return str(entry["idcode"]).upper()
    return None


def _cable_with(text: str, idcode: str) -> str | None:
    """Acha o cabo cuja cadeia lista um IDCODE.

    Parameters
    ----------
    text : str
        A saída do `jtagconfig`.
    idcode : str
        O IDCODE a procurar.

    Returns
    -------
    str or None
        A linha do cabo (por exemplo `1) USB-Blaster [1-2]`), ou None
        quando nenhum cabo lista o IDCODE.
    """
    cable = ""
    for line in text.splitlines():
        if line[:1].isdigit():
            cable = line.strip()
        elif idcode in line.upper():
            return cable
    return None


def check_cable(
    probe: Probe | None = None, idcode: str | None = None
) -> Check:
    """Verifica se o cabo JTAG da placa está conectado.

    Parameters
    ----------
    probe : Callable, optional
        Retorna o texto do `jtagconfig`; substituído nos testes.
    idcode : str, optional
        IDCODE da FPGA da placa. Com ele, a verificação procura o cabo
        cuja cadeia lista esse chip, o que importa em um computador com
        várias placas; sem ele, qualquer cabo serve.

    Returns
    -------
    Check
        Passa quando o cabo é encontrado; não é obrigatória, pois um
        projeto pode ser compilado sem placa.
    """
    text = (probe or probe_jtag)()
    if idcode is not None:
        cable = _cable_with(text, idcode)
        found = cable is not None
        detail = (
            f"{cable} has {idcode}"
            if found
            else (
                f"no cable lists {idcode}; check the USB cable and the power "
                "of the board"
            )
        )
        return Check(f"JTAG cable ({idcode})", found, detail, required=False)
    seen = "USB-Blaster" in text and "Unable" not in text
    return Check(
        "JTAG cable",
        seen,
        text.splitlines()[0] if seen else (text or "no output"),
        required=False,
    )


def render(checks: list[Check]) -> str:
    """Escreve o relatório das verificações.

    Parameters
    ----------
    checks : list of Check
        Os resultados.

    Returns
    -------
    str
        Uma linha por verificação.
    """
    marks = {True: "ok     ", False: "FAILED "}
    return "\n".join(
        f"{marks[c.ok] if c.required or c.ok else 'warning'} "
        f"{c.name}: {c.detail}"
        for c in checks
    )


def passed(checks: list[Check]) -> bool:
    """Diz se todas as verificações obrigatórias passaram.

    Parameters
    ----------
    checks : list of Check
        Os resultados.

    Returns
    -------
    bool
        True quando nenhuma verificação obrigatória falhou.
    """
    return all(c.ok for c in checks if c.required)
