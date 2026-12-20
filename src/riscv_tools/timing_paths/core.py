"""Piores caminhos de temporização de um Quartus, por registrador.

O Timing Analyzer relata os caminhos um bit por vez (``r_alu_out[13]``).
Este módulo pede a ele os piores caminhos de setup de cada domínio de
clock e depois junta os bits de um registrador numa linha só, para que o
caminho crítico se leia como "deste registrador para aquele" e um
estágio que domina apareça de imediato. É só mecanismo, sem política.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.process import NO_LIMIT, allow_only, run_tool
from riscv_tools.quartus_values import revision

TCL_FILE = Path(__file__).parent / "tcl" / "paths.tcl"
PATH_PREFIX = "PATH\t"
FIELDS = 6
PIPELINE_STAGES = {
    "reg_if_id": "IF/ID",
    "reg_id_ex": "ID/EX",
    "reg_ex_mem": "EX/MEM",
    "reg_mem_wb": "MEM/WB",
}
_BIT_INDEX = re.compile(r"\[\d+\]$")
_INSTANCE_NAME = re.compile(r"^[\w.$]+:([\w.$\[\]]+)$")


@dataclass(frozen=True)
class TimingPath:
    """Um caminho de setup como o Timing Analyzer o relata.

    Parameters
    ----------
    clock : str
        Clock do registrador de destino.
    slack : float
        Folga de setup em ns (negativa reprova).
    delay : float
        Atraso do caminho de dados em ns.
    source : str
        Nome hierárquico do nó de origem.
    destination : str
        Nome hierárquico do nó de destino.
    """

    clock: str
    slack: float
    delay: float
    source: str
    destination: str


@dataclass(frozen=True)
class PathGroup:
    """Os caminhos que têm o mesmo clock, origem e destino.

    Parameters
    ----------
    clock : str
        Clock dos registradores de destino.
    source : str
        Registrador de origem sem o índice de bit, com o estágio do
        pipeline.
    destination : str
        Registrador de destino sem o índice de bit, com o estágio do
        pipeline.
    paths : int
        Quantos bits do par aparecem entre os caminhos relatados.
    slack : float
        Pior folga do grupo em ns.
    delay : float
        Maior atraso de dados do grupo em ns.
    """

    clock: str
    source: str
    destination: str
    paths: int
    slack: float
    delay: float


def parse_paths(output: str) -> list[TimingPath]:
    """Lê as linhas de caminho da saída do ``paths.tcl``.

    Parameters
    ----------
    output : str
        Tudo o que o script imprimiu.

    Returns
    -------
    list of TimingPath
        Os caminhos na ordem em que o script os imprimiu.

    Raises
    ------
    ValueError
        Uma linha de caminho não tem os campos esperados.
    """
    paths: list[TimingPath] = []
    for line in output.splitlines():
        if not line.startswith(PATH_PREFIX):
            continue
        fields = line.rstrip("\n").split("\t")
        if len(fields) != FIELDS:
            raise ValueError(f"malformed path line: {line!r}")
        _, clock, slack, delay, source, destination = fields
        paths.append(
            TimingPath(clock, float(slack), float(delay), source, destination)
        )
    return paths


def register_of(node: str) -> str:
    """Nomeia um nó pelo registrador e pelo estágio do pipeline dele.

    Parameters
    ----------
    node : str
        Nome hierárquico do nó, como
        ``core:CORE|reg_mem_wb:u_reg_mem_wb|r_x[3]``.

    Returns
    -------
    str
        O nó sem o índice de bit, com o estágio na frente quando está
        num registrador de pipeline (``MEM/WB r_x``), ou o caminho
        abaixo do topo nos outros casos.
    """
    parts = _BIT_INDEX.sub("", node).split("|")
    name = parts[-1]
    for part in parts[:-1]:
        entity = part.split(":", 1)[0]
        if entity in PIPELINE_STAGES:
            return f"{PIPELINE_STAGES[entity]} {name}"
    trail = [_INSTANCE_NAME.sub(r"\1", part) for part in parts]
    return "|".join(trail[-3:])


def group_paths(paths: list[TimingPath]) -> list[PathGroup]:
    """Junta os bits de cada par de registradores num grupo.

    Parameters
    ----------
    paths : list of TimingPath
        Os caminhos a juntar.

    Returns
    -------
    list of PathGroup
        Um grupo por clock, registrador de origem e registrador de
        destino, com a pior folga primeiro.
    """
    groups: dict[tuple[str, str, str], list[TimingPath]] = {}
    for path in paths:
        key = (
            path.clock,
            register_of(path.source),
            register_of(path.destination),
        )
        groups.setdefault(key, []).append(path)
    rows = [
        PathGroup(
            clock=clock,
            source=source,
            destination=destination,
            paths=len(members),
            slack=min(m.slack for m in members),
            delay=max(m.delay for m in members),
        )
        for (clock, source, destination), members in groups.items()
    ]
    return sorted(rows, key=lambda row: (row.slack, row.clock, row.source))


def format_table(groups: list[PathGroup]) -> str:
    """Desenha os grupos como uma tabela Markdown.

    Parameters
    ----------
    groups : list of PathGroup
        Os grupos a mostrar.

    Returns
    -------
    str
        A tabela, uma linha por grupo.
    """
    lines = [
        "| Clock | Source | Destination | Bits | Slack (ns) | Delay (ns) |",
        "| :--- | :--- | :--- | ---: | ---: | ---: |",
    ]
    lines.extend(
        f"| `{g.clock}` | `{g.source}` | `{g.destination}` | {g.paths} "
        f"| {g.slack:.3f} | {g.delay:.3f} |"
        for g in groups
    )
    return "\n".join(lines) + "\n"


def run_timing_paths(
    project_dir: Path, project_name: str, npaths: int = 30, model: str = "slow"
) -> list[TimingPath]:
    """Roda o Timing Analyzer num projeto e lê os piores caminhos.

    Parameters
    ----------
    project_dir : Path
        Diretório do projeto Quartus, onde está o banco de dados
        compilado.
    project_name : str
        Nome do projeto (o .qpf sem a extensão).
    npaths : int, optional
        Caminhos de setup a pedir em cada domínio de clock.
    model : str, optional
        ``slow`` (1100 mV, 85 C) ou ``fast``.

    Returns
    -------
    list of TimingPath
        Os caminhos de todos os domínios.

    Raises
    ------
    RuntimeError
        O analisador falhou.
    ValueError
        O nome do projeto seria lido como opção.
    """
    cmd = [
        "quartus_sta",
        "-t",
        str(TCL_FILE),
        revision(project_name),
        str(npaths),
        model,
    ]
    done = run_tool(
        cmd,
        cwd=project_dir,
        capture_output=True,
        text=True,
        check=False,
        allowed=allow_only(cmd[0]),
        timeout=NO_LIMIT,
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"quartus_sta failed ({done.returncode}): {done.stderr}"
        )
    return parse_paths(done.stdout)
