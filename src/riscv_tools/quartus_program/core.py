"""Compila o projeto Quartus inteiro e programa a placa (lento)."""

import re
import shlex
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from riscv_tools import instruction_images, mem_edit
from riscv_tools.contained_path import contained
from riscv_tools.memory_map.parts import Part
from riscv_tools.proc import run_streaming
from riscv_tools.quartus_values import program_operation, revision

# Apelido simples: os chamadores e a documentação deste módulo citam
# "_run_captured"; ver riscv_tools.proc.run_streaming para o motivo da
# transmissão e da classificação da saída, compartilhado com
# jtag.link.run.
_run_captured = run_streaming

# Script de compilação único de todos os projetos, no lugar dos
# <projeto>_synth.tcl de cada plataforma.
COMPILE_TCL = Path(__file__).resolve().parent / "tcl" / "compile.tcl"
STOP_POINTS = ("map", "fit", "sta")
_GENERIC = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=([0-9]+)$")
DEFAULT_SEED = 5


@dataclass(frozen=True)
class CompileOptions:
    """Opções da compilação além do fluxo completo de sempre.

    Attributes
    ----------
    seed : int or None
        Semente do posicionamento; `None` mantém a do projeto.
    generics : tuple of (str, int)
        Generics do topo trocados só nesta compilação.
    stop_after : str or None
        `map`, `fit` ou `sta`; `None` roda o fluxo inteiro.
    compile_only : bool
        Não programa a placa depois de compilar.
    """

    seed: int | None = None
    generics: tuple[tuple[str, int], ...] = field(default_factory=tuple)
    stop_after: str | None = None
    compile_only: bool = False

    @property
    def uses_script(self) -> bool:
        """Diz se a compilação passa pelo script único."""
        return bool(self.seed is not None or self.generics or self.stop_after)

    @property
    def programs(self) -> bool:
        """Diz se a placa é programada depois da compilação."""
        return not self.compile_only and self.stop_after is None


def parse_generics(items: list[str]) -> tuple[tuple[str, int], ...]:
    """Lê os `NOME=VALOR` da linha de comando.

    Parameters
    ----------
    items : list of str
        Os argumentos `--generic`.

    Returns
    -------
    tuple of (str, int)
        Nome e valor de cada generic.

    Raises
    ------
    ValueError
        Se um argumento não é `NOME=inteiro`.
    """
    out: list[tuple[str, int]] = []
    for item in items:
        found = _GENERIC.match(item)
        if found is None:
            raise ValueError(f"--generic {item!r}: expected NAME=INTEGER")
        out.append((found.group(1), int(found.group(2))))
    return tuple(out)


def compile_command(project_name: str, options: CompileOptions) -> list[str]:
    """Monta o comando de compilação.

    Parameters
    ----------
    project_name : str
        A revisão do projeto.
    options : CompileOptions
        As opções.

    Returns
    -------
    list of str
        O fluxo direto do Quartus sem opções, ou o script único com
        semente, ponto de parada e generics.

    Raises
    ------
    ValueError
        Se o nome da revisão seria lido como uma opção.
    """
    revision(project_name)
    if not options.uses_script:
        return ["quartus_sh", "--flow", "compile", project_name]
    seed = DEFAULT_SEED if options.seed is None else options.seed
    return [
        "quartus_sh",
        "-t",
        str(COMPILE_TCL),
        project_name,
        str(seed),
        options.stop_after or "full",
        *(f"{name}={value}" for name, value in options.generics),
    ]


def program_only(hardware_name: str, project_dir: Path, sof_file: str) -> None:
    """Reprograma a placa a partir do .sof existente, sem recompilar.

    Leva cerca de 10 s em vez dos minutos de uma compilação completa, e
    basta quando o projeto não mudou (só o conteúdo da memória de
    instruções, que é carregado por JTAG). A placa inicia com a memória
    de instruções embutida no .sof, então o chamador ainda precisa
    escrever a memória de instruções do teste atual e pulsar o sinal de
    reinício depois.

    Parameters
    ----------
    hardware_name : str
        O nome do cabo JTAG com que programar (ver
        jtag.detect_jtag_hardware), fixado explicitamente pelo -c do
        quartus_pgm para que o cabo de uma segunda placa não seja
        escolhido por engano.
    project_dir : Path
        Caminho do diretório do projeto Quartus (quartus.project_dir no
        config.yaml do projeto).
    sof_file : str
        Caminho (relativo a project_dir) do .sof compilado, passado ao
        quartus_pgm (quartus.sof_file).

    Returns
    -------
    None

    Raises
    ------
    FileNotFoundError
        sof_file não existe (por exemplo, um full_reconfigure anterior
        foi interrompido depois da limpeza de stale_cache_dirs, mas
        antes de o Assembler produzir um novo); não há de onde
        reprogramar, e o chamador deve recorrer a full_reconfigure.
    ValueError
        sof_file está fora de project_dir, ou o caminho tem um caractere
        que o `quartus_pgm -o` interpretaria.
    """
    # As instâncias de memória podem receber outros índices no projeto
    # novo.
    mem_edit.invalidate()
    sof_path = contained(project_dir, sof_file)
    if not sof_path.is_file():
        raise FileNotFoundError(
            f"{sof_path} does not exist; need a full compile first"
        )
    pgm_cmd = [
        "quartus_pgm",
        "-c",
        hardware_name,
        "-m",
        "JTAG",
        "-o",
        program_operation(str(sof_path)),
    ]
    _run_captured(pgm_cmd)


@dataclass(frozen=True)
class QuartusProject:
    """A configuração Quartus que compilar e programar exigem.

    Attributes
    ----------
    hardware_name : str
        O nome do cabo JTAG com que programar (ver
        jtag.detect_jtag_hardware), fixado explicitamente pelo -c do
        quartus_pgm para que o cabo de uma segunda placa não seja
        escolhido por engano.
    project_dir : Path
        Caminho do diretório do projeto Quartus (quartus.project_dir no
        config.yaml do projeto).
    project_name : str
        Nome do projeto/revisão Quartus passado ao `quartus_sh --flow
        compile` (quartus.project_name).
    sof_file : str
        Caminho (relativo a project_dir) do .sof compilado, passado ao
        quartus_pgm (quartus.sof_file).
    stale_cache_dirs : list of str
        Nomes de diretórios (relativos a project_dir) a apagar antes de
        compilar, porque o cache de compilação incremental do Quartus
        não acompanha o conteúdo do init_file como fonte do projeto
        (quartus.stale_cache_dirs).
    """

    hardware_name: str
    project_dir: Path
    project_name: str
    sof_file: str
    stale_cache_dirs: list[str]


@dataclass(frozen=True)
class MifInit:
    """Um .mif embutido como conteúdo inicial de uma memória.

    Attributes
    ----------
    target : str
        Caminho (relativo a project_dir) de onde a megafunção de memória
        lê o init_file na compilação (por exemplo,
        quartus.instr_mif_target); `path` é copiado para cá antes de
        compilar.
    path : Path
        Caminho do .mif a embutir como conteúdo inicial da memória.
    emulated : tuple of Part, optional
        As memórias emuladas entre várias memórias de instruções: o
        programa é dividido em um arquivo para cada uma, ao lado de
        `target`.
    origin : int, optional
        O endereço da palavra 0 de `path` (memory.instr_origin).
    """

    target: str
    path: Path
    emulated: tuple[Part, ...] = ()
    origin: int = 0


def full_reconfigure(
    project: QuartusProject,
    rom: MifInit | None,
    boot_memory: MifInit | None = None,
    options: CompileOptions | None = None,
) -> None:
    """Compila o projeto Quartus inteiro e programa a placa.

    Embute rom.path como init_file da ROM e depois programa a placa. É o
    caminho lento: rode uma vez no começo para obter um bitstream de
    base, e de novo como recurso quando um teste recarregado por JTAG
    esgota o tempo.

    Parameters
    ----------
    project : QuartusProject
        O projeto Quartus a compilar e programar.
    rom : MifInit or None
        O .mif a embutir como conteúdo inicial da ROM; None mantém o do
        próprio projeto.
    boot_memory : MifInit, optional
        O .mif a embutir como conteúdo inicial do bootloader
        compartilhado (quartus.boot_memory_mif_target), só para um
        projeto com a divisão BOOT_MEMORY/memória de instruções/memória
        de dados. Só é escrito por esta compilação completa, nunca por
        teste.
    options : CompileOptions, optional
        Semente, generics, ponto de parada e só compilar; sem elas, o
        fluxo é o `quartus_sh --flow compile` direto mais a programação.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        Um alvo, um diretório de cache ou o .sof está fora de
        project_dir, ou o nome do projeto ou o caminho do .sof seria
        lido como outra
        coisa. Nesse caso nada é gravado nem apagado.
    """
    # As instâncias de memória podem receber outros índices no projeto
    # novo.
    mem_edit.invalidate()
    project_dir = project.project_dir
    # Cada valor é verificado antes da primeira escrita ou remoção.
    options = options or CompileOptions()
    compile_cmd = compile_command(project.project_name, options)
    operation = program_operation(
        str(contained(project_dir, project.sof_file))
    )
    copies = [
        (init, contained(project_dir, init.target))
        for init in (rom, boot_memory)
        if init is not None
    ]
    caches = [
        contained(project_dir, stale) for stale in project.stale_cache_dirs
    ]

    for init, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(init.path, target)
        instruction_images.write(
            target.parent, list(init.emulated), init.path, init.origin
        )

    for stale in caches:
        shutil.rmtree(stale, ignore_errors=True)

    # Compilar e programar rodam em UMA cadeia bash -c, e não em duas
    # chamadas subprocess.run(): o quartus_pgm lançado sozinho logo
    # depois do quartus_sh falha com "Can't scan JTAG chain" (erro 87),
    # seja qual for a espera entre os dois, enquanto os mesmos dois
    # comandos em um único shell funcionam.
    pgm_cmd = [
        "quartus_pgm",
        "-c",
        project.hardware_name,
        "-m",
        "JTAG",
        "-o",
        operation,
    ]
    chain = [shlex.join(compile_cmd)]
    if options.programs:
        chain.append(shlex.join(pgm_cmd))
    script = f"cd {shlex.quote(str(project_dir))} && " + " && ".join(chain)
    _run_captured(["bash", "-c", script])
