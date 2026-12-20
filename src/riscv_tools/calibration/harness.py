"""Mede os perfis de uma família com o comando de compilação.

Para cada perfil, o harness copia o projeto para um diretório de
trabalho, escreve o perfil no ``platform.yaml`` da cópia, regenera o
pacote do mapa de memória com ``generate-memory-map`` e roda o script de
compilação do projeto só na síntese (``quartus_map``), sob a trava da
máquina. Ele não sintetiza de outro jeito, o script é o que o projeto já
tem. O resumo de cada execução vai para um registro com a semente, o hash
das fontes e a versão do Quartus, em YAML para poder ser versionado.
"""

import fcntl
import hashlib
import os
import re
import shutil
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.calibration.profiles import ProfileDef, ProfileList
from riscv_tools.contained_path import contained
from riscv_tools.lock_file import open_lock
from riscv_tools.memory_map.core_profile import legacy_to_core
from riscv_tools.process import (
    NO_LIMIT,
    QUICK,
    ToolTimeoutError,
    allow_only,
    run_tool,
)
from riscv_tools.quartus_program.core import CompileOptions, compile_command
from riscv_tools.quartus_reports import (
    ResourceUsage,
    parse_fit_report,
    parse_map_report,
    succeeded,
)

IGNORED = (".git", ".venv", "build", "db", "output_files", "incremental_db")
CONSTANT = re.compile(
    r"((?:[ \t]*--[^\n]*\n)*[ \t]*constant\s+(\w+)\s*:[^;]*;\n)", re.I
)
QSF_FILE = re.compile(
    r"^set_global_assignment\s+-name\s+"
    r"(?:VHDL_FILE|VERILOG_FILE|SYSTEMVERILOG_FILE|SDC_FILE|QIP_FILE|"
    r"MIF_FILE)\s+(?:-\w+\s+\S+\s+)*(?:\"([^\"]+)\"|(\S+))",
    re.M,
)
INTERRUPT_PERIPHERALS = ("CLINT", "PLIC")
QSF_DEVICE = re.compile(
    r"^set_global_assignment\s+-name\s+DEVICE\s+(\S+)", re.M
)
QUARTUS_TIMEOUT_S = 3600
Log = Callable[[str], None]


def _no_log(_: str) -> None:
    """Descarta uma mensagem."""


@dataclass(frozen=True)
class Tools:
    """Os comandos que o harness inicia.

    Parameters
    ----------
    riscv_tools : tuple of str
        Comando que inicia o ``riscv-tools``.
    quartus_sh : str
        O executável ``quartus_sh``.
    """

    riscv_tools: tuple[str, ...] = ("riscv-tools",)
    quartus_sh: str = "quartus_sh"


@dataclass(frozen=True)
class RunOptions:
    """Como uma execução se comporta.

    Parameters
    ----------
    keep : bool
        Mantém as cópias de trabalho (para depuração).
    log : callable
        Recebe as mensagens de progresso.
    stop_after : str
        ``"map"`` (só síntese) ou ``"fit"``. Com ``"fit"``, o registro
        também leva o que o fitter relatou, para medir a razão entre os
        dois.
    """

    keep: bool = False
    log: Log = field(default=_no_log)
    stop_after: str = "map"


@dataclass(frozen=True)
class Settings:
    """Onde o harness trabalha e que ferramentas chama.

    Parameters
    ----------
    project : Path
        Raiz do projeto original, que nunca é alterado.
    work_dir : Path
        Diretório das cópias descartáveis.
    out_dir : Path
        Diretório dos registros crus.
    lock : Path
        Arquivo de trava do Quartus da máquina.
    tools : Tools
        Os comandos do ``riscv-tools`` e do ``quartus_sh``.
    run : RunOptions
        Se mantém as cópias, onde registra e onde para.
    """

    project: Path
    work_dir: Path
    out_dir: Path
    lock: Path
    tools: Tools = Tools()
    run: RunOptions = RunOptions()


@contextmanager
def machine_lock(path: Path, log: Log = _no_log) -> Generator[None]:
    """Segura a trava exclusiva do Quartus da máquina.

    Parameters
    ----------
    path : Path
        Arquivo de trava, ``/tmp/quartus-<host>.lock``, o mesmo que as
        outras frentes tomam com ``flock``.
    log : callable, optional
        Recebe uma mensagem quando a trava não está livre de imediato.

    Yields
    ------
    None
        Enquanto a trava está tomada.

    Raises
    ------
    NotALockError
        O caminho é um link ou algo que não é um arquivo comum.
    """
    fd = open_lock(path)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log(f"waiting for {path}")
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def copy_project(root: Path, dest: Path) -> None:
    """Copia o projeto sem controle de versão nem saída de build.

    Parameters
    ----------
    root : Path
        Raiz do projeto (o repositório pai com os módulos).
    dest : Path
        Diretório novo, que não pode existir.
    """
    shutil.copytree(root, dest, ignore=shutil.ignore_patterns(*IGNORED))


def apply_profile(platform: Path, definition: ProfileDef) -> None:
    """Escreve um perfil num ``platform.yaml`` (uma cópia dele).

    Sem o extra Interrupts, a seção ``interrupts`` e os slots do CLINT e
    do PLIC saem, como o gerador exige.

    Parameters
    ----------
    platform : Path
        O ``platform.yaml`` da cópia de trabalho.
    definition : ProfileDef
        O perfil.
    """
    data = cast(
        "dict[str, Any]", yaml.safe_load(platform.read_text(encoding="utf-8"))
    )
    data.pop("profile", None)
    data.pop("extras", None)
    data["core"] = legacy_to_core(definition.profile, list(definition.extras))
    memory = cast("dict[str, Any]", data["memory"])
    for side, kbit in (
        ("instructions", definition.icache_kbit),
        ("data", definition.dcache_kbit),
    ):
        segment = cast("list[dict[str, Any]]", memory[side])[0]
        segment["cache"] = {"size_bits": kbit * 1024}
    if "Interrupts" not in definition.extras:
        data.pop("interrupts", None)
        data["peripherals"] = {
            name: item
            for name, item in data["peripherals"].items()
            if name not in INTERRUPT_PERIPHERALS
        }
    platform.write_text(
        yaml.safe_dump(data, sort_keys=False), encoding="utf-8"
    )


def complete_package(package: Path, reference: str) -> list[str]:
    """Completa o pacote gerado com as constantes que o topo lê.

    O topo do projeto lê as constantes das interrupções
    (``PLIC_ADDR_WIDTH``, ``IRQ_*``) mesmo quando o perfil não tem
    nenhuma, então um pacote gerado sem elas não elabora. As declarações
    que faltam vêm do pacote da plataforma sem alteração.

    Parameters
    ----------
    package : Path
        O pacote gerado da cópia de trabalho.
    reference : str
        Texto do pacote gerado da plataforma sem alteração.

    Returns
    -------
    list of str
        Nomes das constantes acrescentadas.
    """
    text = package.read_text(encoding="utf-8")
    present = {name.lower() for _, name in CONSTANT.findall(text)}
    added = [
        (block, name)
        for block, name in CONSTANT.findall(reference)
        if name.lower() not in present
    ]
    if added:
        end = text.rindex("end package")
        text = text[:end] + "".join(b for b, _ in added) + text[end:]
        package.write_text(text, encoding="utf-8")
    return [name for _, name in added]


def sources_hash(project: Path, qsf: Path, extra: Sequence[Path]) -> str:
    """Faz o hash das fontes que o Quartus lê.

    Parameters
    ----------
    project : Path
        Raiz do projeto (de trabalho).
    qsf : Path
        Arquivo de configuração, cujas atribuições de arquivo nomeiam as
        fontes.
    extra : sequence of Path
        Arquivos que moldam a execução sem estar no arquivo de
        configuração, como o ``platform.yaml``.

    Returns
    -------
    str
        SHA-256 sobre o caminho relativo e os bytes de cada arquivo.
    """
    names = {
        (qsf.parent / (quoted or bare)).resolve()
        for quoted, bare in QSF_FILE.findall(qsf.read_text(encoding="utf-8"))
    }
    names |= {path.resolve() for path in (qsf, *extra)}
    digest = hashlib.sha256()
    for path in sorted(names):
        if path.is_file():
            digest.update(str(path.relative_to(project.resolve())).encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _git(root: Path, *args: str) -> str | None:
    """Roda o git em ``root``, ou None quando falha."""
    done = run_tool(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=QUICK,
    )
    return done.stdout if done.returncode == 0 else None


def revisions(root: Path) -> dict[str, str]:
    """Lê o commit do projeto e de cada módulo dele.

    Parameters
    ----------
    root : Path
        Raiz do projeto original (um repositório git).

    Returns
    -------
    dict of {str: str}
        ``"."`` e o caminho de cada submódulo com o commit dele, vazio
        quando o git não sabe dizer.
    """
    head = _git(root, "rev-parse", "HEAD")
    modules = _git(root, "submodule", "status")
    if head is None or modules is None:
        return {}
    result = {".": head.strip()}
    for line in modules.splitlines():
        parts = line.strip().lstrip("+-U").split()
        if len(parts) > 1:
            result[parts[1]] = parts[0]
    return result


def run_generate(
    riscv_tools: Sequence[str], root: Path, platform: str
) -> None:
    """Regenera os arquivos do mapa de memória de uma cópia.

    Parameters
    ----------
    riscv_tools : sequence of str
        Comando que inicia o ``riscv-tools`` (um invólucro de container,
        por exemplo).
    root : Path
        Raiz da cópia de trabalho.
    platform : str
        YAML de plataforma relativo à raiz.

    Raises
    ------
    RuntimeError
        Quando o gerador falha.
    """
    done = run_tool(
        [
            *riscv_tools,
            "--root",
            str(root),
            "generate-memory-map",
            "--platform",
            platform,
        ],
        capture_output=True,
        text=True,
        check=False,
        allowed=allow_only(riscv_tools[0]),
        timeout=NO_LIMIT,
    )
    if done.returncode != 0:
        msg = f"generate-memory-map failed: {done.stdout}{done.stderr}"
        raise RuntimeError(msg)


def _package_path(work: Path, platform: str) -> Path:
    """Localiza o pacote VHDL gerado que a plataforma nomeia."""
    data = cast(
        "Mapping[str, Any]",
        yaml.safe_load((work / platform).read_text(encoding="utf-8")),
    )
    vhdl = cast("Mapping[str, Any]", data["generate"])["vhdl"]
    return work / str(cast("Mapping[str, Any]", vhdl)["path"])


def materialize(
    plan: ProfileList,
    definition: ProfileDef,
    work: Path,
    riscv_tools: Sequence[str],
) -> list[str]:
    """Escreve um perfil numa cópia e regenera o pacote dela.

    Parameters
    ----------
    plan : ProfileList
        O plano da família.
    definition : ProfileDef
        O perfil.
    work : Path
        Cópia de trabalho do projeto.
    riscv_tools : sequence of str
        Comando que inicia o ``riscv-tools``.

    Returns
    -------
    list of str
        Constantes que complete_package acrescentou ao pacote.
    """
    run_generate(riscv_tools, work, plan.platform)
    package = _package_path(work, plan.platform)
    reference = package.read_text(encoding="utf-8")
    apply_profile(work / plan.platform, definition)
    run_generate(riscv_tools, work, plan.platform)
    return complete_package(package, reference)


def generate_project(
    plan: ProfileList, work: Path, riscv_tools: Sequence[str]
) -> tuple[Path, str]:
    """Escreve o projeto Quartus da placa com o ``board generate``.

    O pacote do mapa de memória da cópia de trabalho é uma fonte do
    projeto, o componente nomeado em ``plan.targets``.

    Parameters
    ----------
    plan : ProfileList
        O plano da família, com ``board`` e ``targets``.
    work : Path
        Cópia de trabalho do projeto.
    riscv_tools : sequence of str
        Comando que inicia o ``riscv-tools``.

    Returns
    -------
    tuple
        A pasta do projeto gerado e o nome da revisão dele.

    Raises
    ------
    RuntimeError
        Quando o gerador falha ou não deixa arquivo de projeto.
    """
    out = work / "build"
    done = run_tool(
        [
            *riscv_tools,
            "--root",
            str(work),
            "--board",
            plan.board,
            "board",
            "generate",
            "--platform",
            plan.platform,
            "--out",
            str(out),
            "--accept-inferred-pins",
            "--no-boot-image",
            *(item for name in plan.targets for item in ("--target", name)),
        ],
        capture_output=True,
        text=True,
        check=False,
        allowed=allow_only(riscv_tools[0]),
        timeout=NO_LIMIT,
    )
    projects = sorted(out.glob("*/*.qpf"))
    if done.returncode != 0 or len(projects) != 1:
        msg = f"board generate failed: {done.stdout}{done.stderr}"
        raise RuntimeError(msg)
    return projects[0].parent, projects[0].stem


def _device(qsf: Path) -> str | None:
    """Lê o dispositivo que um arquivo de configuração mira."""
    found = QSF_DEVICE.search(qsf.read_text(encoding="utf-8"))
    return found.group(1) if found else None


def _project(
    plan: ProfileList, work: Path, riscv_tools: Sequence[str]
) -> tuple[Path, str, Path]:
    """Acha a pasta, a revisão e a configuração de uma execução."""
    if plan.board:
        folder, revision = generate_project(plan, work, riscv_tools)
        return folder, revision, folder / f"{revision}.qsf"
    qsf = work / plan.qsf
    return (work / plan.synth).parent, qsf.stem, qsf


def run_synthesis(
    plan: ProfileList,
    definition: ProfileDef,
    work: Path,
    settings: Settings,
    project: tuple[Path, str] | None = None,
) -> tuple[list[str], str]:
    """Roda o comando de compilação do projeto até o ponto de parada.

    Num projeto escrito à mão, é o script dele. Num projeto gerado, é o
    único script de compilação que o ``program --stop-after`` roda, de
    modo que não há outro jeito de sintetizar.

    Parameters
    ----------
    plan : ProfileList
        O plano da família.
    definition : ProfileDef
        O perfil, cujos generics vão ao script como ``NAME=value``.
    work : Path
        Cópia de trabalho do projeto.
    settings : Settings
        Dá o executável ``quartus_sh`` e o ponto de parada.
    project : tuple, optional
        Pasta e revisão de um projeto gerado.

    Returns
    -------
    tuple
        O comando que rodou e o log dele.

    Raises
    ------
    RuntimeError
        Quando o script falha ou estoura o tempo.
    """
    if project is not None:
        folder, revision = project
        command = compile_command(
            revision,
            CompileOptions(
                seed=plan.seed,
                generics=tuple(definition.generics.items()),
                stop_after=settings.run.stop_after,
                compile_only=True,
            ),
        )
        command[0] = settings.tools.quartus_sh
    else:
        script = work / plan.synth
        folder = script.parent
        command = [
            settings.tools.quartus_sh,
            "-t",
            script.name,
            str(plan.seed),
            settings.run.stop_after,
            *(f"{k}={v}" for k, v in definition.generics.items()),
        ]
    try:
        done = run_tool(
            command,
            cwd=folder,
            capture_output=True,
            text=True,
            check=False,
            allowed=allow_only(command[0]),
            timeout=QUARTUS_TIMEOUT_S,
        )
    except ToolTimeoutError as error:
        msg = f"{definition.id}: synthesis timed out"
        raise RuntimeError(msg) from error
    if done.returncode != 0:
        tail = "\n".join(done.stdout.splitlines()[-15:])
        msg = f"{definition.id}: synthesis failed\n{tail}"
        raise RuntimeError(msg)
    command[:] = [Path(item).name if "/" in item else item for item in command]
    return command, done.stdout


def read_synthesis(folder: Path) -> ResourceUsage:
    """Lê os relatórios de síntese que a execução deixou no projeto.

    Parameters
    ----------
    folder : Path
        Pasta do projeto Quartus (o ``output_files`` dele os tem).

    Returns
    -------
    ResourceUsage
        Os recursos após a síntese.

    Raises
    ------
    RuntimeError
        Quando o relatório falta ou a síntese não teve sucesso.
    """
    output = folder / "output_files"
    reports = sorted(output.glob("*.map.rpt"))
    if not reports:
        msg = f"no map.rpt in {output}"
        raise RuntimeError(msg)
    report = reports[0]
    summary = report.with_suffix(".summary")
    usage = parse_map_report(
        report.read_text(encoding="utf-8", errors="replace"),
        summary.read_text(encoding="utf-8") if summary.exists() else None,
    )
    if not succeeded(usage) or usage.logic is None:
        msg = f"{report}: synthesis did not succeed"
        raise RuntimeError(msg)
    return usage


def read_fit(folder: Path) -> ResourceUsage:
    """Lê os relatórios do fitter que a execução deixou no projeto.

    Parameters
    ----------
    folder : Path
        Pasta do projeto Quartus.

    Returns
    -------
    ResourceUsage
        Os recursos após o fitter.

    Raises
    ------
    RuntimeError
        Quando o relatório falta ou o fitter não teve sucesso.
    """
    output = folder / "output_files"
    reports = sorted(output.glob("*.fit.rpt"))
    summaries = sorted(output.glob("*.fit.summary"))
    if not reports:
        msg = f"no fit.rpt in {output}"
        raise RuntimeError(msg)
    usage = parse_fit_report(
        reports[0].read_text(encoding="utf-8", errors="replace"),
        summaries[0].read_text(encoding="utf-8") if summaries else None,
    )
    if not succeeded(usage) or usage.logic is None:
        msg = f"{reports[0]}: fitter did not succeed"
        raise RuntimeError(msg)
    return usage


def record_of(
    plan: ProfileList,
    definition: ProfileDef,
    usage: ResourceUsage,
    facts: Mapping[str, Any],
    fitted: ResourceUsage | None = None,
) -> dict[str, Any]:
    """Monta o registro cru de uma medição.

    Parameters
    ----------
    plan : ProfileList
        O plano da família.
    definition : ProfileDef
        O perfil.
    usage : ResourceUsage
        O que a síntese relatou.
    facts : mapping
        ``sources_hash``, ``revisions``, ``added_constants``,
        ``command``, ``elapsed_s`` e ``device`` (do arquivo de
        configuração quando o resumo não o nomeia).
    fitted : ResourceUsage, optional
        O que o fitter relatou, que acrescenta ``fit_result``.

    Returns
    -------
    dict of {str: Any}
        O registro, na ordem que o arquivo mantém.
    """

    def amount(value: Any) -> int | None:
        return None if value is None else int(value.used)

    record = {
        "id": definition.id,
        "group": definition.group,
        "family": plan.family,
        "unit": plan.unit,
        "profile": definition.profile,
        "extras": list(definition.extras),
        "icache_kbit": definition.icache_kbit,
        "dcache_kbit": definition.dcache_kbit,
        "generics": dict(definition.generics),
        "holdout": definition.holdout,
        "seed": plan.seed,
        "tool": f"Quartus {usage.meta.get('version', '?')}",
        "device": usage.meta.get("device"),
        "measured_on": date.today().isoformat(),
        **{key: facts[key] for key in facts},
        "result": {
            "logic": amount(usage.logic),
            "registers": usage.registers,
            "ram_bits": amount(usage.ram_bits),
            "multipliers": amount(usage.multipliers),
            "plls": amount(usage.plls),
            "pins": amount(usage.pins),
        },
        "entities": [
            {
                "name": item.name,
                "depth": item.depth,
                "luts": item.luts,
                "registers": item.registers,
                "memory_bits": item.memory_bits,
            }
            for item in usage.entities
            if item.depth <= 1
        ],
    }
    if fitted is not None:
        record["fit_result"] = {
            "logic": amount(fitted.logic),
            "registers": fitted.registers,
            "ram_bits": amount(fitted.ram_bits),
            "multipliers": amount(fitted.multipliers),
            "plls": amount(fitted.plls),
            "pins": amount(fitted.pins),
        }
    return record


def is_current(
    path: Path,
    seed: int,
    digest: str,
    generics: Any,
    with_fit: bool = False,
) -> bool:
    """Diz se um registro já tem exatamente esta medição.

    Uma execução que para depois do fitter precisa também dos números
    dele.
    """
    if not path.exists():
        return False
    old = cast(
        "Mapping[str, Any]", yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    return (
        old.get("sources_hash") == digest
        and old.get("seed") == seed
        and old.get("generics") == dict(generics)
        and (not with_fit or "fit_result" in old)
    )


def _record_path(settings: Settings, definition: ProfileDef) -> Path:
    """Localiza o registro de um perfil na pasta dos registros."""
    return contained(settings.out_dir, f"{definition.id}.yaml")


def measure(
    plan: ProfileList,
    definition: ProfileDef,
    settings: Settings,
) -> str:
    """Mede um perfil e escreve o registro dele.

    Parameters
    ----------
    plan : ProfileList
        O plano da família.
    definition : ProfileDef
        O perfil.
    settings : Settings
        Onde estão o projeto, a área de trabalho e as ferramentas.

    Returns
    -------
    str
        ``"measured"`` ou ``"current"`` (um registro desta exata medição
        já existia).

    Raises
    ------
    ValueError
        Quando a cópia de trabalho ou o registro do id ficaria fora da
        pasta dele, e então nada é removido nem escrito.
    """
    work = contained(settings.work_dir, definition.id)
    _record_path(settings, definition)
    if work.exists():
        shutil.rmtree(work)
    copy_project(settings.project, work)
    try:
        return _measure_in(plan, definition, settings, work)
    finally:
        if not settings.run.keep:
            shutil.rmtree(work, ignore_errors=True)


def _measure_in(
    plan: ProfileList,
    definition: ProfileDef,
    settings: Settings,
    work: Path,
) -> str:
    """Mede um perfil na cópia do projeto e escreve o registro."""
    added = materialize(plan, definition, work, settings.tools.riscv_tools)
    project = _project(plan, work, settings.tools.riscv_tools)
    digest = sources_hash(work, project[2], [work / plan.platform])
    target = _record_path(settings, definition)
    if is_current(
        target,
        plan.seed,
        digest,
        definition.generics,
        settings.run.stop_after == "fit",
    ):
        return "current"
    usage, fitted, command, elapsed = _synthesize(
        plan, definition, settings, work, project
    )
    facts = {
        "sources_hash": digest,
        "revisions": revisions(settings.project),
        "added_constants": added,
        "command": command,
        "elapsed_s": elapsed,
        "device": usage.meta.get("device") or _device(project[2]),
    }
    settings.out_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(
        yaml.safe_dump(
            record_of(plan, definition, usage, facts, fitted),
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return "measured"


def _synthesize(
    plan: ProfileList,
    definition: ProfileDef,
    settings: Settings,
    work: Path,
    project: tuple[Path, str, Path],
) -> tuple[ResourceUsage, ResourceUsage | None, list[str], int]:
    """Roda a síntese sob a trava da máquina e lê os relatórios.

    Retorna o uso, o uso após o fitter (None a não ser que a execução
    pare depois dele), o comando e os segundos decorridos.
    """
    folder, revision, _ = project
    started = time.monotonic()
    with machine_lock(settings.lock, settings.run.log):
        command, _ = run_synthesis(
            plan,
            definition,
            work,
            settings,
            (folder, revision) if plan.board else None,
        )
    usage = read_synthesis(folder)
    fitted = read_fit(folder) if settings.run.stop_after == "fit" else None
    return usage, fitted, command, round(time.monotonic() - started)


def run_all(
    plan: ProfileList,
    settings: Settings,
    only: Sequence[str] = (),
) -> dict[str, str]:
    """Mede os perfis do plano um depois do outro.

    Um perfil cujo registro já tem as mesmas fontes, semente e generics é
    pulado, de modo que uma execução interrompida continua.

    Parameters
    ----------
    plan : ProfileList
        O plano da família.
    settings : Settings
        Onde estão o projeto, a área de trabalho e as ferramentas.
    only : sequence of str, optional
        Ids a medir. Todos quando vazio.

    Returns
    -------
    dict of {str: str}
        Id do perfil para ``"measured"`` ou ``"current"``.

    Raises
    ------
    ValueError
        Quando um id de ``only`` não está no plano.
    """
    ids = {item.id for item in plan.profiles}
    unknown = [name for name in only if name not in ids]
    if unknown:
        msg = f"unknown profile id(s): {', '.join(unknown)}"
        raise ValueError(msg)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    outcome: dict[str, str] = {}
    for definition in plan.profiles:
        if only and definition.id not in only:
            continue
        settings.run.log(f"profile {definition.id}")
        outcome[definition.id] = measure(plan, definition, settings)
        settings.run.log(f"  {outcome[definition.id]}")
    return outcome
