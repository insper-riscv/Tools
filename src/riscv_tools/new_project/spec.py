"""As escolhas que definem um projeto novo e as validações delas."""

import re
from collections.abc import Collection
from dataclasses import dataclass

from riscv_tools.new_project.naming import check_slug, check_title

SECTOR_BYTES = 4096
BANK_COUNT = 2
TARGETS = ("fpga", "simulation", "asic")
CONSOLES = ("jtag", "pins")
AVAILABLE_TARGETS = TARGETS
FPGA = "fpga"
SIMULATION = "simulation"
ASIC = "asic"
_SIZE = re.compile(r"(\d+)([KM]?)")
_UNITS = {"": 1, "K": 1024, "M": 1024 * 1024}
_OFF_WORDS = ("off", "0", "no")


class ChoiceError(ValueError):
    """Uma escolha não aceita, com um código que o aplicativo entende.

    Parameters
    ----------
    code : str
        `invalid_spec`, `unknown_board` ou `unavailable_target`.
    message : str
        O que não é aceito.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class _Named:
    """O nome, a placa e o perfil de um projeto novo.

    Um campo deixado em None assume o padrão da placa.

    Parameters
    ----------
    name : str
        Identificador do projeto (o nome convertido), com letras
        minúsculas, dígitos e hifens. Ele nomeia a plataforma, a pasta e
        os arquivos.
    board : str
        Uma placa do catálogo.
    profile : str or None
        Perfil do core (`rv32im_zicclsm_zicntr_zihpm`).
    """

    name: str
    board: str
    profile: str | None = None


@dataclass(frozen=True)
class _Sizes(_Named):
    """Os tamanhos das memórias de um projeto novo.

    Parameters
    ----------
    instr_bytes : int or None
        Tamanho da memória de instruções (a região da memória de
        instruções), em bytes.
    data_bytes : int or None
        Tamanho da região da memória de dados, em bytes.
    icache_bits : int or None
        Tamanho da cache de instruções em bits; 0 a desliga.
    dcache_bits : int or None
        Tamanho da cache de dados em bits; 0 a desliga.
    """

    instr_bytes: int | None = None
    data_bytes: int | None = None
    icache_bits: int | None = None
    dcache_bits: int | None = None


@dataclass(frozen=True)
class ProjectSpec(_Sizes):
    """O que a pessoa escolheu para o projeto novo.

    Um campo deixado em None assume o padrão da placa. Além dos campos
    de `_Named` e `_Sizes` (nome, placa, perfil e tamanhos das
    memórias), há os seguintes.

    Parameters
    ----------
    title : str or None
        O nome do projeto como a pessoa digitou; None significa o
        identificador.
    peripherals : tuple of str
        Os periféricos pedidos, entre os que a placa oferece; a UART do
        console sempre é listada.
    target : str
        Para que serve o projeto, `fpga`, `simulation` ou `asic`.
    software : bool
        Se o projeto compila programas C.
    console : str or None
        `jtag` ou `pins` (a UART em dois pinos da placa); None usa o do
        alvo.
    """

    title: str | None = None
    peripherals: tuple[str, ...] = ()
    target: str = "fpga"
    software: bool = True
    console: str | None = None

    @property
    def display(self) -> str:
        """O nome a mostrar, como foi digitado ou o identificador."""
        return self.name if self.title is None else self.title


def parse_size(text: str) -> int:
    """Transforma um tamanho como `64K`, `1M` ou `4096` em bytes.

    Parameters
    ----------
    text : str
        O tamanho, com sufixo `K` ou `M` opcional.

    Returns
    -------
    int
        O tamanho em bytes.

    Raises
    ------
    ValueError
        Se o texto não for um tamanho positivo.
    """
    found = _SIZE.fullmatch(text.strip().upper())
    if found is None or int(found[1]) == 0:
        raise ValueError(f"size {text!r} must look like 64K, 1M or 4096")
    return int(found[1]) * _UNITS[found[2]]


def parse_cache(text: str) -> int:
    """Lê o tamanho de uma cache em bits, ou `off`.

    Parameters
    ----------
    text : str
        `off` (ou `0`) ou um número de bits.

    Returns
    -------
    int
        O tamanho em bits; 0 para uma cache desligada.

    Raises
    ------
    ValueError
        Se o texto não for `off` nem um número de bits.
    """
    word = text.strip().lower()
    if word in _OFF_WORDS:
        return 0
    if not word.isdigit():
        raise ValueError(f"cache {text!r} must be off or a size in bits")
    return int(word)


def _check_console(console: str | None) -> None:
    """Recusa um console que não esteja em `CONSOLES`."""
    if console is not None and console not in CONSOLES:
        raise ValueError(
            f"unknown console {console!r}; use one of: {', '.join(CONSOLES)}"
        )


def _check_simulation(spec: ProjectSpec) -> None:
    """Recusa o que um projeto simulado não tem."""
    if spec.board:
        raise ValueError("a simulation project has no board")
    if spec.console == "pins":
        raise ValueError("a simulation project has the console jtag")
    if spec.icache_bits or spec.dcache_bits:
        raise ValueError(
            "the simulated memories are in the core, without caches"
        )


def _check_asic(spec: ProjectSpec) -> None:
    """Recusa o que um projeto ASIC não tem."""
    if spec.board:
        raise ValueError("an asic project has no board")
    if spec.console == "jtag":
        raise ValueError(
            "an asic project has the console pins; there is no Virtual JTAG"
        )
    if spec.icache_bits or spec.dcache_bits:
        raise ValueError("an asic project has no caches")


_BOARDLESS = {SIMULATION: _check_simulation, ASIC: _check_asic}


def _check_sizes(spec: ProjectSpec) -> None:
    """Recusa tamanhos de memória que o alvo não divide em setores."""
    # Só a FPGA divide a memória de instruções em duas bancas.
    banks = BANK_COUNT if spec.target != ASIC else 1
    unit = SECTOR_BYTES * banks
    if spec.instr_bytes is not None and spec.instr_bytes % unit:
        raise ValueError(
            f"the instruction memory "
            f"holds two banks of whole {SECTOR_BYTES}-byte "
            f"sectors, so its size must be a multiple of {unit} bytes"
        )
    if spec.data_bytes is not None and spec.data_bytes % SECTOR_BYTES:
        raise ValueError(
            f"the data memory size must be a multiple of {SECTOR_BYTES} bytes"
        )


def validate(
    spec: ProjectSpec,
    boards: Collection[str],
    profiles: Collection[str],
) -> None:
    """Valida as escolhas contra o catálogo e a matriz de perfis.

    Parameters
    ----------
    spec : ProjectSpec
        As escolhas.
    boards : Collection of str
        As placas do catálogo.
    profiles : Collection of str
        Os nomes dos perfis válidos.

    Raises
    ------
    ValueError
        Com o primeiro problema encontrado e o que é aceito.
    """
    check_slug(spec.name)
    _check_console(spec.console)
    if spec.target not in AVAILABLE_TARGETS:
        raise ChoiceError(
            "unavailable_target",
            f"the target {spec.target!r} is not available yet; use one "
            f"of: {', '.join(AVAILABLE_TARGETS)}",
        )
    if spec.target in _BOARDLESS:
        _BOARDLESS[spec.target](spec)
        boards = ("",)
    if spec.title is not None:
        check_title(spec.title)
    if spec.board not in boards:
        raise ChoiceError(
            "unknown_board",
            f"unknown board {spec.board!r}; known: "
            f"{', '.join(sorted(boards))}",
        )
    if spec.profile is not None and spec.profile not in profiles:
        raise ValueError(
            f"unknown profile {spec.profile!r}; list them with "
            "`riscv-tools profiles --spec Core/profiles/matrix.yaml "
            "--format names`"
        )
    _check_sizes(spec)
