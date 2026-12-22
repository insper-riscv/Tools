"""Roda os ELFs do ACT4 na placa, a partir da SDRAM.

Cada ELF é uma imagem plana que começa na base da SDRAM. O host a
carrega pela porta de depuração da SDRAM enquanto o core está parado na
memória de boot e depois solta o core:

1. Para cada ELF, o host zera a região da SDRAM, escreve a imagem,
   reinicia o core escrevendo em fromhost e lê a palavra HTIF `tohost`
   até ela ficar ímpar (1 é PASS) ou o tempo acabar.
2. Uma só vez, com o primeiro ELF já na SDRAM, a memória de instruções
   recebe um stub de três instruções (`fence.i`, `lui t0, base` e
   `jr t0`) que manda o core para ele. Um carregador que libera o core
   sozinho ocupa o lugar desse primeiro pulso de fromhost.
3. Com `act.board_display` ligado, o display mostra `AC` e o número do
   ELF (`AC0001`), e o primeiro LED vermelho fica aceso após uma falha.

A placa precisa estar programada com a plataforma da SDRAM e o core
parado.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TypedDict, Unpack

from riscv_tools import (
    bin_to_image,
    display,
    htif,
    rom_writer,
    sdram_debug,
)
from riscv_tools.certify import core as certify_core
from riscv_tools.certify.flash import (
    ElfDoesNotFitError,
    bank_image,
    image_words,
    write_flash_stub,
)
from riscv_tools.certify.segments import load_segments, region_image
from riscv_tools.certify.symbols import elf_symbol
from riscv_tools.config_schema import view
from riscv_tools.config_views import InstrOrigin
from riscv_tools.jtag import JtagLink

_DEFAULT_REGION_BYTES = 0x100000


_DEFAULT_TIMEOUT_S = 30


# O que o resultado de run_elf significa: True é PASS, False é FAIL e
# None é tempo esgotado.
VERDICTS = {True: "PASS", False: "FAIL", None: "TIMEOUT"}


class CodeTooLargeError(ElfDoesNotFitError):
    """O código de um ELF não cabe no armazenamento de instruções."""


@dataclass(frozen=True)
class SdramRegion:
    """Onde e por quanto tempo um ELF roda na SDRAM."""

    base: int
    words: int
    timeout_s: float


def run_elf(
    link: JtagLink,
    cfg: dict[str, Any],
    elf: Path,
    region: SdramRegion,
    start: Callable[[], None] | None = None,
) -> tuple[bool | None, int, float]:
    """Carrega um ELF na SDRAM, roda e lê o `tohost` dele.

    Parameters
    ----------
    link : JtagLink
        Que cabo/chip JTAG usar.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, com
        memory.data_base/fromhost_addr e o backend da memória de dados.
    elf : Path
        O ELF do ACT4.
    region : SdramRegion
        O primeiro endereço da SDRAM, as palavras dela que o ELF pode
        usar (zeradas antes da carga) e quanto esperar pelo `tohost`.
    start : callable, optional
        Libera o core na imagem carregada. Sem ele, o pulso de fromhost.

    Returns
    -------
    tuple of (bool or None, int, float)
        True em PASS, False em FAIL, None em tempo esgotado; o número de
        palavras carregadas; os segundos do reinício até o fim.

    Raises
    ------
    ElfDoesNotFitError
        O ELF ou o `tohost` está fora da região da SDRAM. A placa não é
        tocada.
    """
    tohost_word = (elf_symbol(elf, "tohost") - region.base) // 4
    words = image_words(elf, region.base, region.words)
    sdram_debug.fill(link, 0, region.words, 0)
    sdram_debug.load_words(link, 0, words)

    if start is None:
        htif.pulse_fromhost_configured(link, cfg)
    else:
        start()
    started = time.monotonic()
    while time.monotonic() - started < region.timeout_s:
        (tohost,) = sdram_debug.read_words(link, tohost_word, 1)
        if tohost & 1:
            return tohost == 1, len(words), time.monotonic() - started
    return None, len(words), time.monotonic() - started


def flash_code(cfg: dict[str, Any], elf: Path, sdram_base: int) -> bytes:
    """Monta a imagem de um ELF para o armazenamento de instruções.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, com act.flash_base e, numa
        plataforma cuja memória de boot só roda um banco com cabeçalho
        válido, act.flash_bank e act.flash_entry (o endereço em que o
        código do ELF é ligado, depois da página de cabeçalho e do
        payload do banco).
    elf : Path
        O ELF do ACT4.
    sdram_base : int
        Primeiro endereço da SDRAM, onde o código termina.

    Returns
    -------
    bytes
        O código a partir de `flash_base` ou, quando um banco é nomeado,
        o banco (cabeçalho, payload que salta para o código e o código),
        posto a partir de `memory.instr_origin`, o endereço da palavra 0
        do armazenamento.
    """
    segments = load_segments(elf)
    if cfg["act"].get("flash_bank") is None:
        base = int(str(cfg["act"]["flash_base"]), 0)
        return region_image(segments, base, sdram_base)
    entry = int(str(cfg["act"]["flash_entry"]), 0)
    code = region_image(segments, entry, sdram_base)
    image, base = bank_image(cfg, code, entry, cfg["act"]["flash_bank"])
    # O armazenamento é endereçado cru, com a palavra 0 em
    # memory.instr_origin.
    origin = int(view(cfg, "memory", InstrOrigin).instr_origin or 0)
    return bytes(base - origin) + image


@dataclass(frozen=True)
class BoardRun:
    """O que todo ELF de uma execução na placa compartilha.

    `root` é a raiz do projeto, onde o escritor de instruções acha o
    programador dele. `start` libera o core num ELF carregado na SDRAM,
    e None mantém o pulso de fromhost.
    """

    build_dir: Path
    show_display: bool
    root: Path | None = None
    start: Callable[[], None] | None = None


def run_elf_flash(
    link: JtagLink,
    cfg: dict[str, Any],
    elf: Path,
    region: SdramRegion,
    run: BoardRun,
) -> tuple[bool | None, int, float]:
    """Carrega um ELF nas duas memórias, roda e lê o `tohost`.

    O código e as constantes do ELF vão para o armazenamento do chip de
    FLASH pelo editor de memória, e os dados para a SDRAM pela porta de
    depuração. A memória de boot salta para a memória de instruções após
    o reinício, com um `fence.i` que descarta as linhas do ELF anterior.

    Parameters
    ----------
    link : JtagLink
        Que cabo/chip JTAG usar.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, com
        memory.data_base/fromhost_addr, quartus.instr_mem_instances,
        act.flash_base e act.flash_words (as palavras do armazenamento
        da memória de instruções na FPGA).
    elf : Path
        O ELF do ACT4 do alvo com a memória de instruções atrás das
        caches.
    region : SdramRegion
        O primeiro endereço da SDRAM, as palavras dela que o ELF pode
        usar (zeradas antes da carga) e quanto esperar pelo `tohost`.
    run : BoardRun
        Para onde vai a imagem da memória de instruções e a raiz do
        projeto.

    Returns
    -------
    tuple of (bool or None, int, float)
        True em PASS, False em FAIL, None em tempo esgotado; o número de
        palavras de código na memória de instruções; os segundos do
        reinício até o fim.

    Raises
    ------
    CodeTooLargeError
        O código do ELF não cabe no armazenamento da memória de
        instruções. A placa não é tocada.
    ElfDoesNotFitError
        Os dados ou o `tohost` do ELF estão fora da região da SDRAM. A
        placa não é tocada.
    """
    flash_words = int(cfg["act"]["flash_words"])
    image = flash_code(cfg, elf, region.base)
    if len(image) > flash_words * 4:
        raise CodeTooLargeError(
            f"the code takes {len(image)} bytes, "
            f"the instruction memory storage {flash_words * 4}"
        )
    words = image_words(elf, region.base, region.words)
    bin_path = run.build_dir / "flash_image.bin"
    mif_path = run.build_dir / "flash_image.mif"
    bin_path.write_bytes(image or bytes(4))
    bin_to_image.bin_to_mif(bin_path, mif_path, depth=flash_words)

    tohost_word = (elf_symbol(elf, "tohost") - region.base) // 4
    sdram_debug.fill(link, 0, region.words, 0)
    sdram_debug.load_words(link, 0, words)
    # O carregador da JTAG reinicia o core sozinho, e o editor de
    # memória precisa do pulso de fromhost.
    restarted = rom_writer.write_rom_configured(link, cfg, mif_path, run.root)

    if not restarted:
        htif.pulse_fromhost_configured(link, cfg)
    started = time.monotonic()
    while time.monotonic() - started < region.timeout_s:
        (tohost,) = sdram_debug.read_words(link, tohost_word, 1)
        if tohost & 1:
            return tohost == 1, len(image) // 4, time.monotonic() - started
    return None, len(image) // 4, time.monotonic() - started


class BoardOptions(TypedDict, total=False):
    """Os ajustes opcionais de `run_suite_on_board`."""

    build: bool


def find_elfs(
    act_cfg: dict[str, Any],
    root: Path,
    only: list[str] | None,
    *,
    build: bool,
) -> list[Path]:
    """Lista os ELFs do ACT4 a rodar, construindo antes se pedido.

    Parameters
    ----------
    act_cfg : dict of {str: Any}
        A seção `act` da configuração.
    root : Path
        O diretório raiz do projeto que consome.
    only : list of str or None
        Nomes dos ELFs a manter. Todos quando vazio ou None.
    build : bool
        Constrói antes com o `make` do próprio ACT4.

    Returns
    -------
    list of Path
        Os ELFs a rodar.
    """
    return [
        e
        for e in certify_core.suite_elfs({"act": act_cfg}, root, build=build)
        if not only or e.stem in only
    ]


def run_suite_on_board(
    cfg: dict[str, Any],
    root: Path,
    build_dir: Path,
    link: JtagLink,
    only: list[str] | None = None,
    **options: Unpack[BoardOptions],
) -> dict[str, bool | None]:
    """Constrói os ELFs ACT4 do alvo com SDRAM e roda cada um na placa.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, com
        act.vendor_dir/target_config/extensions/jobs/
        sdram_base/sdram_region_bytes/board_timeout_s, memory e quartus.
    root : Path
        O diretório raiz do projeto que consome.
    build_dir : Path
        Para onde vão os arquivos temporários.
    link : JtagLink
        Que cabo/chip JTAG usar.
    only : list of str, optional
        Nomes dos ELFs a rodar (sem a extensão). Todos se omitido.
    **options : Unpack[BoardOptions]
        Os ajustes por palavra-chave, descritos abaixo.
    build : bool, optional
        Constrói os ELFs antes com o `make` do próprio ACT4. Com False
        usa os ELFs que uma construção anterior deixou no diretório de
        trabalho do ACT4, porque a construção exige o toolchain Ruby e
        Sail, que uma máquina com a placa pode não ter.

    Returns
    -------
    dict of {str: bool or None}
        O resultado de cada ELF, True PASS, False FAIL e None tempo
        esgotado.
    """
    act_cfg = cfg["act"]
    region = _sdram_region(act_cfg)
    elfs = find_elfs(act_cfg, root, only, build=options.get("build", True))
    build_dir.mkdir(parents=True, exist_ok=True)
    run = BoardRun(build_dir, bool(act_cfg.get("board_display", False)), root)
    if act_cfg.get("flash_base") is None:
        start = _stub_starter(link, cfg, run, region.base)
        run = replace(run, start=start)
    return _run_elfs(
        link,
        cfg,
        elfs,
        region,
        run,
    )


def _stub_starter(
    link: JtagLink, cfg: dict[str, Any], run: BoardRun, sdram_base: int
) -> Callable[[], None]:
    """Monta a liberação do core para ELFs que rodam da SDRAM.

    O stub na memória de instruções é escrito na primeira chamada, com o
    primeiro ELF já na SDRAM, porque o carregador da memória de
    instruções libera o core sozinho. Toda outra liberação é o pulso de
    fromhost.

    Parameters
    ----------
    link : JtagLink
        Que cabo/chip JTAG usar.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    run : BoardRun
        Para onde vai a imagem do stub e a raiz do projeto.
    sdram_base : int
        Primeiro endereço da SDRAM.

    Returns
    -------
    callable
        A liberação, a chamar depois de cada carga.
    """
    written = False

    def start() -> None:
        nonlocal written
        if not written:
            written = True
            if write_flash_stub(
                link, cfg, run.build_dir, sdram_base, run.root
            ):
                return
        htif.pulse_fromhost_configured(link, cfg)

    return start


def _sdram_region(act_cfg: dict[str, Any]) -> SdramRegion:
    """Lê a região da SDRAM e o tempo limite da configuração `act:`.

    Parameters
    ----------
    act_cfg : dict of {str: Any}
        A seção `act:` da configuração.

    Returns
    -------
    SdramRegion
        A base, o tamanho em palavras e o tempo limite por ELF.
    """
    return SdramRegion(
        base=int(str(act_cfg["sdram_base"]), 0),
        words=int(
            str(act_cfg.get("sdram_region_bytes", _DEFAULT_REGION_BYTES)), 0
        )
        // 4,
        timeout_s=float(act_cfg.get("board_timeout_s", _DEFAULT_TIMEOUT_S)),
    )


def _run_elfs(
    link: JtagLink,
    cfg: dict[str, Any],
    elfs: list[Path],
    region: SdramRegion,
    run: BoardRun,
) -> dict[str, bool | None]:
    """Roda cada ELF na placa e mostra o número dele no display.

    Parameters
    ----------
    link : JtagLink
        Que cabo/chip JTAG usar.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    elfs : list of Path
        Os ELFs a rodar, em ordem.
    region : SdramRegion
        Onde os ELFs são carregados e quanto cada um pode rodar.
    run : BoardRun
        O diretório dos arquivos temporários e se escreve o número do
        ELF e o sinal de falha no display da placa.

    Returns
    -------
    dict of {str: bool or None}
        O resultado de cada ELF, True PASS, False FAIL e None tempo
        esgotado.
    """
    show_display = run.show_display
    if show_display:
        # Uma sessão nova começa sem falha.
        display.write_fail(link, False)
    results: dict[str, bool | None] = {}
    for index, elf in enumerate(elfs):
        if show_display:
            display.write_display(link, display.encode_act(index + 1))
        passed, detail = _run_one(link, cfg, elf, region, run)
        results[elf.stem] = passed
        if show_display and passed is not True:
            # O primeiro LED vermelho fica aceso depois que um ELF falha
            # ou estoura o tempo.
            display.write_fail(link, True)
        print(f"{elf.stem}: {VERDICTS[passed]} ({detail})")
    return results


def _run_one(
    link: JtagLink,
    cfg: dict[str, Any],
    elf: Path,
    region: SdramRegion,
    run: BoardRun,
) -> tuple[bool | None, str]:
    """Roda um ELF da suíte e descreve a execução.

    Parameters
    ----------
    link : JtagLink
        Que cabo/chip JTAG usar.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    elf : Path
        O ELF do ACT4.
    region : SdramRegion
        Onde o ELF é carregado e quanto pode rodar.
    run : BoardRun
        Para onde vai a imagem da memória de instruções e como o core
        parte.

    Returns
    -------
    tuple of (bool or None, str)
        O veredito (False para um ELF que não cabe e não roda) e o texto
        mostrado ao lado.
    """
    try:
        if cfg["act"].get("flash_base") is not None:
            passed, words, seconds = run_elf_flash(link, cfg, elf, region, run)
        else:
            passed, words, seconds = run_elf(link, cfg, elf, region, run.start)
    except ElfDoesNotFitError as error:
        return False, f"not run: {error}"
    return passed, f"{words * 4} bytes, {seconds:.1f}s"
