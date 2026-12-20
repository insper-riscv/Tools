"""Os padrões de um projeto, que a `Platform` guarda.

O `targets/<alvo>.yaml` tem o que todas as placas compartilham,
inclusive os periféricos que um projeto pode pedir, e o
`boards/<placa>/defaults.yaml` tem as memórias de um projeto novo na
placa. Nada disso é escrito no Tools.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_tools.catalog_location import PLATFORM_FOLDER, boards_folder
from riscv_tools.new_project.data_file import Node, read_data
from riscv_tools.new_project.spec import parse_size

TARGETS_FOLDER = "targets"
# O nome do arquivo de um alvo quando não é o do próprio alvo.
TARGET_FILES = {"asic": "asic-generic"}
BOARD_FILE = "defaults.yaml"
MEMORY_KINDS = ("emulated", "sdram")
SIM_KIND = "onchip"


@dataclass(frozen=True)
class Clock:
    """Um clock da PLL.

    Parameters
    ----------
    mhz : float
        Frequência.
    phase_ps : int or None
        Fase em relação à referência; None quando nenhuma é escrita.
    """

    mhz: float
    phase_ps: int | None = None


@dataclass(frozen=True)
class _PeripheralNeeds:
    """O bloco de um periférico e os papéis de placa que ele exige.

    Parameters
    ----------
    key : str
        Nome do bloco em `peripherals`.
    block : dict of {str: Any}
        Os campos do bloco.
    io : str
        O papel de `io` da placa de que ele precisa; vazio se nenhum.
    bus : str
        O papel de `buses` de que ele precisa; vazio se nenhum.
    copy : int
        Qual cópia do papel de `buses`, a partir de 0.
    """

    key: str
    block: dict[str, Any]
    io: str = ""
    bus: str = ""
    copy: int = 0


@dataclass(frozen=True)
class PeripheralDefault(_PeripheralNeeds):
    """Um periférico que um projeto pode pedir pelo nome.

    Além dos campos de `_PeripheralNeeds` (key, block, io, bus e copy),
    há os seguintes.

    Parameters
    ----------
    output : str
        O tipo de saída de vídeo de que ele precisa; vazio se nenhum.
    parameter : str
        O generic do topo de simulação que o liga; vazio se nenhum.
    width : int
        Pinos (ou dígitos) do papel num alvo sem placa; 0 para um bloco
        sem pinos.
    """

    output: str = ""
    parameter: str = ""
    width: int = 0


@dataclass(frozen=True)
class _Placement:
    """Onde começam as memórias de um projeto novo.

    Parameters
    ----------
    boot_base, boot_bytes : int
        A BOOT_MEMORY.
    instr_base : int
        Primeiro endereço da memória de instruções, onde o programa
        começa.
    data_base : int
        Primeiro endereço da memória de dados.
    """

    boot_base: int
    boot_bytes: int
    instr_base: int
    data_base: int


@dataclass(frozen=True)
class MemoryMap(_Placement):
    """Onde as memórias começam e como a de instruções se comporta.

    Além dos campos de `_Placement` (a BOOT_MEMORY, a memória de
    instruções e a de dados), há os seguintes.

    Parameters
    ----------
    first_latency, next_latency : int
        Ciclos de uma memória de instruções emulada; 0 sem ela.
    sector_bytes : int
        Setor de apagamento da memória de instruções; 0 sem ele.
    wait_restart : int
        Endereço da rotina de espera do carregador.
    """

    first_latency: int
    next_latency: int
    sector_bytes: int
    wait_restart: int


@dataclass(frozen=True)
class BoardDefaults:
    """As memórias com que um projeto novo de uma placa começa.

    Parameters
    ----------
    rom_kind : str
        Tipo da memória de instruções.
    instr_bytes : int
        O tamanho dela.
    ram_kind : str
        `sdram` ou `emulated`.
    data_bytes : int
        Tamanho da memória de dados.
    """

    rom_kind: str
    instr_bytes: int
    ram_kind: str
    data_bytes: int


@dataclass(frozen=True)
class _CoreChoice:
    """O core que um alvo dá a um projeto.

    Parameters
    ----------
    xlen : int
        Largura do core.
    base : str
        `I` ou `E`.
    extensions : tuple of str
        As extensões de um projeto sem perfil.
    hints : tuple of str
        As extensões que todo projeto recebe.
    icache_bits, dcache_bits : int
        Tamanho de cada cache.
    """

    xlen: int
    base: str
    extensions: tuple[str, ...]
    hints: tuple[str, ...]
    icache_bits: int
    dcache_bits: int


@dataclass(frozen=True)
class _Surroundings(_CoreChoice):
    """O core de um alvo e o que o cerca.

    Além dos campos de `_CoreChoice` (largura, base, extensões e
    caches), há os seguintes.

    Parameters
    ----------
    clocks : dict of {str: Clock}
        Os clocks por papel.
    memory : MemoryMap
        Onde as memórias começam.
    console : str
        O console da plataforma.
    mtime_hz : int
        Frequência do `mtime` do CLINT.
    plic_priority_bits : int
        Largura da prioridade do PLIC.
    video : dict of {str: Any}
        O `io.video` de um projeto com vídeo.
    peripherals : dict of {str: PeripheralDefault}
        Os periféricos pelo nome que o `--peripherals` aceita.
    """

    clocks: dict[str, Clock]
    memory: MemoryMap
    console: str
    mtime_hz: int
    plic_priority_bits: int
    video: dict[str, Any]
    peripherals: dict[str, PeripheralDefault]


@dataclass(frozen=True)
class Target(_Surroundings):
    """O que os projetos de um alvo compartilham.

    Além dos campos de `_CoreChoice` e `_Surroundings`, há os seguintes.

    Parameters
    ----------
    clock_hz : int
        Frequência do clock das interrupções, quando o alvo não tem
        clocks próprios; 0 usa a de `clocks`.
    memories : BoardDefaults or None
        As memórias com que um projeto de uma placa começa.
    """

    clock_hz: int = 0
    memories: BoardDefaults | None = None


def _size(node: Node, key: str) -> int:
    """Lê um tamanho escrito como número ou como `64K`."""
    return parse_size(str(node.values.get(key)))


def _clocks(node: Node) -> dict[str, Clock]:
    """Lê os clocks de um alvo."""
    found: dict[str, Clock] = {}
    for name in node.values:
        entry = node.node(name)
        phase = (
            entry.number("phase_ps") if "phase_ps" in entry.values else None
        )
        found[name] = Clock(entry.real("mhz"), phase)
    return found


def _memory_map(data: Node) -> MemoryMap:
    """Lê onde as memórias começam."""
    memory = data.node("memory")
    boot = memory.node("boot")
    rom = memory.node("instructions")
    first, following, sector = 0, 0, 0
    if "latency" in rom.values:
        latency = rom.node("latency")
        first, following = latency.number("first"), latency.number("next")
        sector = rom.number("sector_bytes")
    return MemoryMap(
        boot.number("base"),
        _size(boot, "size"),
        rom.number("base"),
        memory.node("data").number("base"),
        first,
        following,
        sector,
        data.node("boot").number("wait_restart"),
    )


def _sim_memories(data: Node) -> BoardDefaults | None:
    """Lê as memórias que um alvo sem placas dá a si mesmo."""
    memory = data.node("memory")
    sides = [memory.node(name) for name in ("instructions", "data")]
    if "size" not in sides[0].values:
        return None
    rom, ram = (_size(side, "size") for side in sides)
    return BoardDefaults(
        sides[0].text("type"), rom, sides[1].text("type"), ram
    )


def _peripheral(node: Node) -> PeripheralDefault:
    """Lê uma entrada de `peripherals`."""
    optional = {
        key: node.text(key)
        for key in ("io", "bus", "output", "parameter")
        if key in node.values
    }
    copy = node.number("copy") if "copy" in node.values else 0
    width = node.number("width") if "width" in node.values else 0
    return PeripheralDefault(
        node.text("key"),
        node.mapping("block"),
        copy=copy,
        width=width,
        **optional,
    )


_OLD_KEYS = (
    ("core", "type", "xlen"),
    ("cache", "instructions_bits", "l1i_bits"),
    ("cache", "data_bits", "l1d_bits"),
)


def _refuse_old_keys(path: Path, core: Node, cache: Node) -> None:
    """Recusa uma chave de arquivo de alvo que mudou de nome."""
    blocks = {"core": core, "cache": cache}
    for block, old, new in _OLD_KEYS:
        if old in blocks[block].values:
            raise ValueError(
                f"{path}: {block}.{old}: the key is called {block}.{new}"
            )


def target_file(workspace: Path, target: str) -> Path:
    """Dá o arquivo da `Platform` com os padrões de um alvo."""
    name = TARGET_FILES.get(target, target)
    return workspace / PLATFORM_FOLDER / TARGETS_FOLDER / f"{name}.yaml"


def load_target(workspace: Path, target: str) -> Target:
    """Lê da `Platform` os padrões de um alvo.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho.
    target : str
        `fpga`, `simulation` ou `asic`.

    Returns
    -------
    Target
        Os padrões.

    Raises
    ------
    ValueError
        Se o arquivo não existir ou faltar um campo.
    """
    data = read_data(target_file(workspace, target))
    core = data.node("core")
    cache = data.node("cache")
    _refuse_old_keys(target_file(workspace, target), core, cache)
    interrupts = data.node("interrupts")
    peripherals = data.node("peripherals")
    return Target(
        core.number("xlen"),
        core.text("base"),
        core.names("extensions"),
        core.names("hints"),
        cache.number("l1i_bits"),
        cache.number("l1d_bits"),
        _clocks(data.node("clocks")) if "clocks" in data.values else {},
        _memory_map(data),
        data.text("console"),
        interrupts.number("mtime_hz"),
        interrupts.number("plic_priority_bits"),
        data.mapping("video") if "video" in data.values else {},
        {
            name: _peripheral(peripherals.node(name))
            for name in peripherals.values
        },
        interrupts.number("clock_hz")
        if "clock_hz" in interrupts.values
        else 0,
        _sim_memories(data),
    )


def load_board_defaults(workspace: Path, board: str) -> BoardDefaults:
    """Lê as memórias de um projeto novo numa placa.

    Parameters
    ----------
    workspace : Path
        Raiz do espaço de trabalho.
    board : str
        Uma placa do catálogo.

    Returns
    -------
    BoardDefaults
        As memórias.

    Raises
    ------
    ValueError
        Se a placa não tiver `defaults.yaml`, ou se nele faltar um campo
        ou houver um tipo de memória que um projeto novo não usa.
    """
    data = read_data(boards_folder(workspace) / board / BOARD_FILE)
    memory = data.node("memory")
    sides = [memory.node(name) for name in ("instructions", "data")]
    kinds = [side.text("type") for side in sides]
    if kinds[0] != "emulated" or kinds[1] not in MEMORY_KINDS:
        raise ValueError(
            f"{board}/{BOARD_FILE}: a new project has an emulated "
            "instruction memory and an emulated or sdram data memory"
        )
    rom, ram = (_size(side, "size") for side in sides)
    return BoardDefaults(kinds[0], rom, kinds[1], ram)
