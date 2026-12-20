"""Lê os campos de placa de um `platform.yaml`.

Uma plataforma que nomeia uma placa (`board` ou `boards`) também escolhe
o backend das memórias externas, os clocks, o console e os papéis de
entradas e saídas que quer. Os campos mais antigos (o mapa, o perfil, os
periféricos) são do módulo do mapa de memória, e este lê só os novos,
com as mesmas checagens de tipo dos outros arquivos do catálogo.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from riscv_tools.board_schema.board import GENERAL_ROLES, role_section
from riscv_tools.board_schema.delegate import Delegate
from riscv_tools.board_schema.fields import Section, raise_if
from riscv_tools.board_schema.platform_video import (
    PlatformVideo,
    parse_platform_video,
)
from riscv_tools.config_files import read_config
from riscv_tools.memory_map.parts import data_parts, parts
from riscv_tools.memory_map.platform_format import normalize

BACKENDS = ("emulado", "dispositivo")
DEVICES = {
    "instr": ("nor", "flash-interna", "serial", "sdram", "sram"),
    "data": ("sdram", "sram"),
}
CONSOLES = ("jtag", "pins")
NEEDS = ("required", "optional")
CLOCK_NAMES = ("core", "fetch", "mem")


@dataclass(frozen=True)
class MemoryUse:
    """Como a plataforma realiza uma memória externa.

    Parameters
    ----------
    external : bool
        Se a região fica atrás da porta externa do core.
    backend : str or None
        `emulado` ou `dispositivo`, None numa região interna.
    device : str or None
        O tipo de dispositivo, com o backend `dispositivo`.
    latency : tuple of int or None
        O primeiro acesso e o seguinte, em ciclos, de uma memória
        emulada.
    sector_bytes : int or None
        O setor de uma memória de instruções emulada.
    fetch : bool
        Se a porta de instruções do core também alcança a memória de
        dados (execução a partir da memória de dados).
    storage : str
        Onde a FPGA guarda uma memória emulada, `block` (blocos de
        memória de dados) ou `lut` (lógica).
    """

    external: bool
    backend: str | None = None
    device: str | None = None
    latency: tuple[int, int] | None = None
    sector_bytes: int | None = None
    fetch: bool = False
    storage: str = "block"


@dataclass(frozen=True)
class Clock:
    """Um clock que a plataforma pede.

    Parameters
    ----------
    mhz : float
        A frequência.
    phase_ps : int
        A fase em relação à referência, em picossegundos.
    cas_latency : int or None
        A latência CAS da SDRAM (só no `mem`); None mantém o padrão do
        controlador.
    pin_phase_ps : int or None
        A fase do clock do pino da SDRAM (só no `mem`); None mantém a da
        placa.
    """

    mhz: float
    phase_ps: int
    cas_latency: int | None = None
    pin_phase_ps: int | None = None


@dataclass(frozen=True)
class IoNeed:
    """Um papel de entradas e saídas que a plataforma quer.

    Parameters
    ----------
    count : int
        Quantas unidades (LEDs, chaves, dígitos).
    need : str
        `required` ou `optional`.
    """

    count: int
    need: str


@dataclass(frozen=True)
class PlatformTargets:
    """As placas sobre as quais uma plataforma é construída.

    Parameters
    ----------
    board : str
        `auto` ou o nome de uma placa.
    boards : tuple of str
        As placas sobre as quais a plataforma é construída.
    """

    board: str
    boards: tuple[str, ...]


@dataclass(frozen=True)
class PlatformConsoleIo:
    """O console e as entradas e saídas de uma plataforma.

    Parameters
    ----------
    console : str
        `jtag` ou `pins`.
    io : dict of str to IoNeed
        Os papéis de entradas e saídas.
    """

    console: str
    io: dict[str, IoNeed]


@dataclass(frozen=True)
class PlatformBoardFields:
    """Os campos de placa de uma plataforma.

    Cada campo de `targets` e de `wiring` também é um atributo somente
    leitura (`fields.board` lê `fields.targets.board`).

    Parameters
    ----------
    name : str
        O nome da plataforma.
    targets : PlatformTargets
        O `board` e as `boards` da plataforma.
    memories : dict of str to MemoryUse
        As memórias externas, com as chaves `instr` e `data`.
    clocks : dict of str to Clock
        Os clocks, com as chaves `core`, `fetch` e `mem`.
    wiring : PlatformConsoleIo
        O console e os papéis de entradas e saídas.
    top : tuple of str
        Os componentes cujo fecho contém os `needs`.
    video : PlatformVideo or None
        O que a plataforma pede da saída de vídeo; None quando não pede.
    """

    name: str
    targets: PlatformTargets
    memories: dict[str, MemoryUse]
    clocks: dict[str, Clock]
    wiring: PlatformConsoleIo
    top: tuple[str, ...]
    video: PlatformVideo | None = None

    board: ClassVar[Delegate[str]] = Delegate("targets")
    boards: ClassVar[Delegate[tuple[str, ...]]] = Delegate("targets")
    console: ClassVar[Delegate[str]] = Delegate("wiring")
    io: ClassVar[Delegate[dict[str, IoNeed]]] = Delegate("wiring")

    def candidates(self) -> tuple[str, ...]:
        """Lista as placas contra as quais a plataforma é conferida.

        Returns
        -------
        tuple of str
            A placa nomeada e a lista `boards`, sem repetições; vazio
            quando a placa é `auto` e a lista é vazia.
        """
        named = () if self.board == "auto" else (self.board,)
        return tuple(dict.fromkeys((*named, *self.boards)))


def declares_board(platform: dict[str, Any]) -> bool:
    """Diz se uma plataforma usa os campos de placa.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    bool
        True quando `board` ou `boards` está escrito.
    """
    return "board" in platform or "boards" in platform


def _is_power_of_two(value: int) -> bool:
    """Diz se um inteiro é uma potência de dois.

    Parameters
    ----------
    value : int
        O número.

    Returns
    -------
    bool
        True quando há exatamente um bit ligado.
    """
    return value > 0 and value & (value - 1) == 0


def _latency(entry: Section) -> tuple[int, int] | None:
    """Lê a `latency` de uma memória emulada.

    Parameters
    ----------
    entry : Section
        A memória.

    Returns
    -------
    tuple of int or None
        O primeiro acesso e o seguinte.
    """
    latency = entry.section("latency", required=False)
    if latency is None:
        return None
    first = latency.integer("first", minimum=1)
    following = latency.integer("next", minimum=1)
    latency.done()
    return None if first is None or following is None else (first, following)


def _check_combination(
    entry: Section, key: str, use: MemoryUse, several: bool
) -> None:
    """Confere que campos podem aparecer juntos numa memória.

    Parameters
    ----------
    entry : Section
        A memória.
    key : str
        `instr` ou `data`.
    use : MemoryUse
        O que foi lido.
    several : bool
        A busca alcança uma memória de dados externa de qualquer tipo.
    """
    if use.external and use.backend is None:
        entry.fail("backend", "is required when external is true")
    if not use.external and "backend" in entry.raw:
        entry.fail("backend", "is only valid when external is true")
    if use.backend == "dispositivo" and "device" not in entry.raw:
        entry.fail("device", "is required with the backend dispositivo")
    if use.backend != "dispositivo" and "device" in entry.raw:
        entry.fail("device", "is only valid with the backend dispositivo")
    _check_emulated_only(entry, key, use, several)


def _check_emulated_only(
    entry: Section, key: str, use: MemoryUse, several: bool
) -> None:
    """Confere os campos que só uma memória emulada pode ter.

    Parameters
    ----------
    entry : Section
        A memória.
    key : str
        `instr` ou `data`.
    use : MemoryUse
        O que foi lido.
    several : bool
        A busca alcança uma memória de dados externa de qualquer tipo.
    """
    if use.backend != "emulado" and "latency" in entry.raw:
        entry.fail("latency", "is only valid with the backend emulado")
    through = several or use.device == "sdram"
    reached = key == "data" and use.external and through
    if "fetch" in entry.raw and not reached:
        entry.fail("fetch", "is only valid for the data memory in the sdram")
    if key == "data" and "sector_bytes" in entry.raw:
        entry.fail("sector_bytes", "is only valid for the instruction memory")
    if "sector_bytes" in entry.raw and use.backend != "emulado":
        entry.fail("sector_bytes", "is only valid with the backend emulado")


def _memory_use(
    parent: Section, key: str, several: bool = False
) -> MemoryUse | None:
    """Lê `memory.instr` ou `memory.data`.

    Parameters
    ----------
    parent : Section
        A seção `memory`.
    key : str
        `instr` ou `data`.
    several : bool, optional
        A busca alcança uma memória de dados externa de qualquer tipo.

    Returns
    -------
    MemoryUse or None
        A memória; None quando ausente.
    """
    entry = parent.section(key, required=False)
    if entry is None:
        return None
    # As mensagens citam o segmento como o platform.yaml o escreve.
    side = "instructions" if key == "instr" else "data"
    entry.label = f"{parent.label}.{side}"
    external = entry.flag("external")
    backend = entry.text("backend", required=False, choices=BACKENDS)
    device = entry.text("device", required=False, choices=DEVICES[key])
    latency = _latency(entry)
    sector = entry.integer("sector_bytes", required=False, minimum=1)
    if sector is not None and not _is_power_of_two(sector):
        entry.fail("sector_bytes", "must be a power of 2")
    fetch = entry.flag("fetch", required=False)
    storage = entry.text("storage", required=False, choices=("block", "lut"))
    if storage is not None and external and backend != "emulado":
        entry.fail(
            "storage",
            "is only valid with the backend emulado or inside the core",
        )
    use = MemoryUse(
        external,
        backend,
        device,
        latency,
        sector,
        fetch,
        storage or "block",
    )
    _check_combination(entry, key, use, several)
    return use


def _mem_clock(entry: Section) -> tuple[int | None, int | None]:
    """Lê os campos que só o clock `mem` tem.

    Parameters
    ----------
    entry : Section
        A seção `clocks.mem`.

    Returns
    -------
    tuple of (int or None, int or None)
        A latência CAS e a fase do clock do pino da SDRAM.
    """
    return (
        entry.integer("cas_latency", required=False, minimum=2),
        entry.integer("pin_phase_ps", required=False, minimum=0),
    )


def _clocks(top: Section) -> dict[str, Clock]:
    """Lê a seção `clocks`.

    Parameters
    ----------
    top : Section
        A plataforma.

    Returns
    -------
    dict of str to Clock
        Os clocks que a plataforma pede.
    """
    section = top.section("clocks")
    found: dict[str, Clock] = {}
    if section is None:
        return found
    for name in CLOCK_NAMES:
        entry = section.section(name, required=name == "core")
        if entry is None:
            continue
        mhz = entry.number("mhz", minimum=0)
        phase = entry.integer("phase_ps", required=False)
        cas, pin_phase = _mem_clock(entry) if name == "mem" else (None, None)
        entry.done()
        if mhz is not None:
            found[name] = Clock(mhz, phase or 0, cas, pin_phase)
    section.done()
    return found


def _io(top: Section) -> dict[str, IoNeed]:
    """Lê a seção `io`.

    Parameters
    ----------
    top : Section
        A plataforma.

    Returns
    -------
    dict of str to IoNeed
        Os papéis que a plataforma quer.
    """
    section = top.section("io", required=False)
    found: dict[str, IoNeed] = {}
    if section is None:
        return found
    for role in section.names():
        entry = role_section(section, role)
        if entry is None:
            continue
        count = entry.integer("count", minimum=1)
        need = entry.text("need", choices=NEEDS)
        if role in GENERAL_ROLES and need == "required":
            entry.fail("need", "must be optional for a role of general use")
        entry.done()
        if count is not None and need is not None:
            found[role] = IoNeed(count, need)
    return found


def _more_memories(platform: dict[str, Any]) -> dict[str, MemoryUse]:
    """Lista as memórias de cada lado depois da primeira.

    As primeiras são `memory.instr` e `memory.data`. O
    `memory_map.segments` já conferiu o tipo de cada uma das outras.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    dict of str to MemoryUse
        As memórias, com as chaves `instr1`, `data1` e assim por diante;
        vazio com uma memória por lado.
    """
    return {
        f"{key}{part.index}": MemoryUse(
            True,
            "emulado" if part.device is None else "dispositivo",
            part.device,
            storage=part.storage,
        )
        for key, listed in (
            ("instr", parts(platform)),
            ("data", data_parts(platform)),
        )
        for part in listed[1:]
    }


def _memories(top: Section, platform: dict[str, Any]) -> dict[str, MemoryUse]:
    """Lê as memórias externas da seção `memory`.

    Parameters
    ----------
    top : Section
        A plataforma.
    platform : dict of str to Any
        A plataforma carregada, para as outras memórias de cada lado.

    Returns
    -------
    dict of str to MemoryUse
        As memórias, com as chaves `instr`, `data` e as de
        `_more_memories`.
    """
    memory = top.section("memory")
    found: dict[str, MemoryUse] = {}
    if memory is None:
        return found
    # A busca alcança qualquer memória de dados no barramento; o alvo
    # ASIC só liga a porta de instruções de memória de dados com várias
    # memórias, que ele não tem.
    reached = platform.get("target") != "asic"
    for key in DEVICES:
        use = _memory_use(memory, key, reached)
        if use is not None:
            found[key] = use
    return found | _more_memories(platform)


def parse_platform_fields(platform: dict[str, Any]) -> PlatformBoardFields:
    """Lê os campos de placa de uma plataforma, conferindo os tipos.

    Os campos do mapa não são lidos aqui, e as chaves que esta função
    não conhece ficam para o módulo que é dono delas.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    PlatformBoardFields
        Os campos.

    Raises
    ------
    SchemaError
        Se um campo faltar, estiver escrito errado ou tiver o tipo
        errado.
    """
    problems: list[str] = []
    top = Section("platform", platform, problems)
    name = top.text("platform", required=False) or ""
    board = top.text("board", required=False) or "auto"
    boards = top.texts("boards", required=False)
    memories = _memories(top, platform)
    clocks = _clocks(top)
    console = top.text("console", required=False, choices=CONSOLES) or "jtag"
    roles = _io(top)
    needed = top.one_or_more("top") if "top" in platform else ()
    video = parse_platform_video(
        platform, top.section("io", required=False), problems
    )
    if any(m.backend == "dispositivo" for m in memories.values()) and (
        "mem" not in clocks
    ):
        problems.append("platform.clocks.mem is required with a device")
    raise_if(problems)
    return PlatformBoardFields(
        name,
        PlatformTargets(board, tuple(boards)),
        memories,
        clocks,
        PlatformConsoleIo(console, roles),
        needed,
        video,
    )


def read_platform_file(path: Path) -> dict[str, Any]:
    """Lê um arquivo de plataforma com a cadeia `extends:` resolvida.

    Parameters
    ----------
    path : Path
        O YAML da plataforma.

    Returns
    -------
    dict of str to Any
        A plataforma mesclada sobre suas bases.
    """
    data = read_config(path)
    normalize(data, path)
    return data
