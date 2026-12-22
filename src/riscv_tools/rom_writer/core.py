"""Carrega instruções novas em uma placa programada, por JTAG."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from riscv_tools import (
    flash_image,
    flash_load,
    flash_loader,
    instruction_images,
    mem_edit,
    mem_validator,
    nor_program,
    sdram_windows,
)
from riscv_tools.bin_to_image import mif_text
from riscv_tools.config_schema import raw_section, view
from riscv_tools.config_views import BuildDir, InstrBase, InstrOrigin, SramCode
from riscv_tools.jtag import JtagLink

MEM_EDIT = "mem_edit"
JTAG_LOADER = "jtag_loader"
NOR_PROGRAM = "nor_program"
SDRAM_DEBUG = "sdram_debug"
METHODS = (MEM_EDIT, JTAG_LOADER, NOR_PROGRAM, SDRAM_DEBUG)


def method_from_config(cfg: dict[str, Any]) -> str:
    """Escolhe pela config como as instruções são escritas.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; usa
        quartus.instr_write_method.

    Returns
    -------
    str
        "mem_edit" (o In-System Memory Content Editor, o padrão),
        "jtag_loader" (o carregador da memória de instruções do
        repositório Memory), "nor_program" (um programa que o host deixa
        na SDRAM grava o banco do chip NOR, ver nor_program) ou
        "sdram_debug" (a memória de instruções é uma janela da SDRAM,
        escrita pela porta de debug dela com o núcleo parado, ver
        flash_load).

    Raises
    ------
    ValueError
        A chave guarda outra coisa.
    """
    method = cfg["quartus"].get("instr_write_method", MEM_EDIT)
    if method not in METHODS:
        raise ValueError(
            f"quartus.instr_write_method is {method!r}, expected one of "
            f"{', '.join(METHODS)}"
        )
    return str(method)


def mif_words(mif_path: Path) -> list[int]:
    """Lê um .mif como a lista de palavras dele, desde o endereço 0.

    Parameters
    ----------
    mif_path : Path
        Caminho do .mif.

    Returns
    -------
    list of int
        Um valor por palavra até a última que o arquivo define; os
        endereços que o arquivo omite são zero.
    """
    parsed = mem_validator.parse_mif_words(mif_path)
    return [parsed.get(i, 0) for i in range(max(parsed, default=-1) + 1)]


def write_rom(
    link: JtagLink,
    instr_mem_instances: Sequence[int],
    mif_path: Path,
    method: str = MEM_EDIT,
    *,
    restart: bool = True,
) -> bool:
    """Carrega instruções novas em uma placa programada, por JTAG.

    Com o método "mem_edit", faz par com htif.pulse_fromhost para o
    núcleo saltar de volta a _start e executar a imagem (ver crt0.S no
    projeto consumidor). Com "jtag_loader", o carregador para o núcleo,
    escreve a única cópia da memória de instruções, confere-a e libera o
    núcleo, que reinicia sozinho a partir da memória de boot.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    instr_mem_instances : sequence of int
        Índices das instâncias da memória de instruções no In-System
        Memory Content Editor (quartus.instr_mem_instances). Toda
        instância recebe o mesmo conteúdo, em ordem, para que uma
        memória de instruções duplicada em várias BRAMs permaneça em
        sincronia. Não é usado pelo método "jtag_loader".
    mif_path : Path
        Caminho do .mif cujo conteúdo substitui a memória de instruções.
    method : str, optional
        "mem_edit" (padrão) ou "jtag_loader".
    restart : bool, optional
        Com "jtag_loader", libera o núcleo depois da conferência. O
        padrão é True. Com False, ele fica parado até que
        flash_loader.release seja chamada.

    Returns
    -------
    bool
        True quando o núcleo foi liberado e reinicia sozinho, então o
        chamador não deve pulsar o fromhost; False quando deve.

    Raises
    ------
    ValueError
        O método é "mem_edit" e instr_mem_instances está vazio.
    """
    if method == JTAG_LOADER:
        flash_loader.load_image(link, mif_words(mif_path), restart=restart)
        return restart
    # A memória de instruções de uma só cópia não é instância do editor:
    # a lista vazia é válida na configuração, mas só o carregador JTAG
    # sabe gravá-la.
    if not instr_mem_instances:
        raise ValueError(
            "the In-System Memory Content Editor has no instance of the "
            "instruction memory to write (quartus.instr_mem_instances is "
            "empty); set quartus.instr_write_method to jtag_loader"
        )
    mem_edit.write_full_multi(link, instr_mem_instances, mif_path)
    return False


def write_rom_configured(
    link: JtagLink,
    cfg: dict[str, Any],
    mif_path: Path,
    root: Path | None = None,
) -> bool:
    """Escreve as instruções do jeito que a config do projeto pede.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; usa
        quartus.instr_write_method e, para "mem_edit",
        quartus.instr_mem_names ou
        quartus.instr_mem_instances (uma lista vazia é válida, pois a
        memória de instruções de uma só cópia não é uma instância do
        editor, mas só "jtag_loader" consegue escrevê-la).
    mif_path : Path
        Caminho do .mif cujo conteúdo substitui a memória de instruções.
    root : Path, optional
        A raiz do projeto, onde "nor_program" acha o programador; o
        diretório atual quando omitido.

    Returns
    -------
    bool
        Como em write_rom: True quando o núcleo reiniciou sozinho.

    Raises
    ------
    ValueError
        O método é "mem_edit" e a memória de instruções não tem
        instância do editor.
    """
    method = method_from_config(cfg)
    memory = raw_section(cfg, "memory")
    if "sram_code" in memory:
        remaining = _write_sram_code(link, cfg, mif_path)
        if remaining is None:
            return True
        mif_path = remaining
    if "instr_first_end" in memory:
        end = int(memory["instr_first_end"])
        end -= int(memory.get("instr_origin") or 0)
        mif_path = instruction_images.first_only(mif_path, end)
    if method == NOR_PROGRAM:
        return write_nor(link, cfg, mif_path, root or Path())
    if method == SDRAM_DEBUG:
        return write_sdram_flash(link, cfg, mif_path)
    # O carregador não usa o editor: não lista a placa à toa.
    instances = (
        [] if method == JTAG_LOADER else mem_edit.rom_instances(link, cfg)
    )
    return write_rom(link, instances, mif_path, method)


def write_nor(
    link: JtagLink, cfg: dict[str, Any], mif_path: Path, root: Path
) -> bool:
    """Grava um `.mif` de instruções no banco A do chip NOR.

    O núcleo fica estacionado em `rv32_wait_restart`, então o chamador
    pulsa o `fromhost` para iniciar o programa novo.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; o programador foi gerado
        pelo `compile` em
        `<build_dir>/nor_programmer/nor_programmer.bin`, relativo a
        `root`.
    mif_path : Path
        O `.mif` da memória de instruções, a imagem do banco em
        `memory.instr_base`.
    root : Path
        A raiz do projeto.

    Returns
    -------
    bool
        False, pois o núcleo não reinicia sozinho.

    Raises
    ------
    ValueError
        `flash_image.bank` não é "A", ou o `.mif` não traz o cabeçalho
        de uma imagem no banco.
    RuntimeError
        O programador não relatou sucesso.
    """
    instr = view(cfg, "memory", InstrBase)
    origin = int(instr.instr_origin or 0)
    image = nor_program.load_bank_image(
        mif_words(mif_path), int(instr.instr_base) - origin
    )
    if cfg.get("flash_image", {}).get("bank", "A") != "A":
        raise ValueError("nor_program writes bank A of the NOR chip")
    dest = int(instr.instr_base)
    programmer = (
        root
        / view(cfg, "paths", BuildDir).build_dir
        / "nor_programmer"
        / "nor_programmer.bin"
    )
    done = nor_program.program_bank(link, cfg, programmer, (image, dest))
    if done != 1:
        raise RuntimeError(f"the NOR programmer failed (tohost {done:#x})")
    return False


def write_sdram_flash(
    link: JtagLink, cfg: dict[str, Any], mif_path: Path
) -> bool:
    """Grava o `.mif` de instruções na janela dele na SDRAM.

    O núcleo fica parado enquanto a imagem é escrita e conferida pelo
    CRC da placa e depois é liberado, então reinicia sozinho a partir da
    memória de boot.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; `memory.sdram_windows` dá a
        janela da memória de instruções.
    mif_path : Path
        O `.mif` da memória de instruções, com a palavra 0 em
        `memory.instr_origin` (0 por padrão).

    Returns
    -------
    bool
        True, pois o núcleo reinicia sozinho.

    Raises
    ------
    flash_load.FlashLoadError
        O bitstream não consegue parar o núcleo, ou o CRC difere.
    sdram_windows.WindowError
        A config não tem janela da memória de instruções.
    """
    window = sdram_windows.window_named(
        sdram_windows.windows_from_config(cfg), "INSTR"
    )
    _load_window(link, cfg, window, mif_words(mif_path))
    return True


def _load_window(
    link: JtagLink,
    cfg: dict[str, Any],
    window: sdram_windows.Window,
    words: Sequence[int],
) -> None:
    """Escreve as palavras de uma janela de um chip com o núcleo parado.

    As palavras contam do endereço 0 do SoC. Com `flash_image`, só o
    cabeçalho e o programa do banco são escritos.
    """
    data = b"".join(w.to_bytes(4, "little") for w in words)
    start = window.base
    origin = int(view(cfg, "memory", InstrOrigin).instr_origin or 0)
    payload = data[start - origin :]
    header_size = 0
    if cfg.get("flash_image"):
        header = flash_image.verify(payload)
        header_size = flash_image.HEADER_SIZE
        payload = payload[: header_size + header.size]
    flash_load.load_flash(
        link, window, flash_load.FlashImage(start, payload, header_size)
    )


def _write_sram_code(
    link: JtagLink, cfg: dict[str, Any], mif_path: Path
) -> Path | None:
    """Escreve a parte de um programa que fica na SRAM.

    A SRAM é escrita pela porta de debug dela, que para o núcleo e
    confere o CRC da placa.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; `memory.sram_code` dá onde
        ficam as instruções na SRAM.
    mif_path : Path
        O `.mif` da memória de instruções, com a palavra 0 em
        `memory.instr_origin` (0 por padrão).

    Returns
    -------
    Path or None
        None quando a SRAM é a primeira memória de instruções, que
        guarda o programa inteiro, então o núcleo reiniciou sozinho;
        caso contrário, uma cópia do `.mif` com as palavras da SRAM
        zeradas, para o método que escreve a primeira memória.

    Raises
    ------
    ValueError
        O programa passa do fim de uma SRAM que é a primeira memória.
    """
    memory = raw_section(cfg, "memory")
    sram = view(cfg, "memory", SramCode)
    code = sram.sram_code
    window = sdram_windows.Window(
        "INSTR", int(code["base"]), int(code["size"]), int(code["offset"])
    )
    words = mif_words(mif_path)
    # Daqui em diante as palavras contam do endereço 0 do SoC.
    lead = int(sram.instr_origin or 0) // 4
    words = [0] * lead + words
    low, high = window.base // 4, window.end // 4
    alone = window.base == int(
        window.base if sram.instr_base is None else sram.instr_base
    )
    if alone and any(words[high:]):
        raise ValueError("the program goes past the instructions in the SRAM")
    if len(words[low:high]):
        _load_window(
            replace(link, sdram_instance=int(code["instance"])),
            # O cabeçalho de banco só existe na primeira memória.
            cfg | {"memory": memory | {"instr_origin": 0}}
            if alone
            else {"memory": {}},
            window,
            words[:high],
        )
    if alone:
        return None
    rest = words[:low] + [0] * len(words[low:high]) + words[high:]
    copy = mif_path.with_name(f"{mif_path.stem}.nosram.mif")
    lines = [f"    {i:04X} : {w:08X};" for i, w in enumerate(rest[lead:])]
    copy.write_text(mif_text(len(rest) - lead, lines), "utf-8")
    return copy
