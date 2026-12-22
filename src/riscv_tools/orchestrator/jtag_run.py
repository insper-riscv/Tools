"""Executa um teste na placa programada e a reprograma."""

import time
from pathlib import Path
from typing import Any

from riscv_tools import (
    board_generate,
    htif,
    instruction_images,
    quartus_program,
    rom_writer,
)
from riscv_tools.config_schema import view
from riscv_tools.config_views import InstrOrigin
from riscv_tools.jtag import JtagLink
from riscv_tools.run_overrides import overrides_of


def run_test_via_jtag(
    cfg: dict[str, Any], link: JtagLink, entry: dict[str, Any], root: Path
) -> int | None:
    """Carrega as instruções de entry, reinicia o núcleo, lê o tohost.

    O reinício é o pulso do sinal de reinício ou, com o carregador da
    memória de instruções (quartus.instr_write_method), a liberação do
    núcleo. Funciona na placa já programada e consulta por até o
    timeout_s de entry.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto (ver settings.load_config):
        usa quartus.instr_mem_instances/data_mem_instance/
        poll_interval_seconds e memory.data_base/fromhost_addr/
        tohost_addr.
    link : JtagLink
        Qual cabo/chip JTAG usar.
    entry : dict of {str: Any}
        Uma entrada do manifesto (de compile --emit mif): usa "mif"
        (caminho relativo a root) e "timeout_s".
    root : Path
        O diretório raiz do projeto consumidor; entry["mif"] é relativo
        a ele.

    Returns
    -------
    int or None
        A palavra baixa do tohost (1 para aprovação, (code << 1) | 1
        para falha) assim que o teste sinaliza o término, ou None se
        entry["timeout_s"] se esgotar antes.
    """
    # O núcleo fica estacionado depois do teste anterior: o tohost dele
    # é limpo primeiro, para que o host nunca confunda o resultado
    # daquele teste com o deste.
    htif.clear_tohost_configured(link, cfg)
    # O carregador da memória de instruções reinicia o núcleo sozinho (a
    # partir da memória de boot, que limpa o tohost de novo); o outro
    # método precisa do pulso.
    if not rom_writer.write_rom_configured(
        link, cfg, root / entry["mif"], root
    ):
        htif.pulse_fromhost_configured(link, cfg)

    poll_s = cfg["quartus"]["poll_interval_seconds"]
    deadline = time.monotonic() + entry["timeout_s"]
    while time.monotonic() < deadline:
        value = htif.read_tohost_configured(link, cfg)
        if htif.is_done(value):
            return value
        time.sleep(poll_s)
    return None


def reconfigure_with_rom(
    cfg: dict[str, Any], link: JtagLink, project_dir: Path, mif_path: Path
) -> None:
    """Recompila com uma imagem de instruções embutida e a programa.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; usa a seção `quartus`.
    link : JtagLink
        Qual cabo/chip JTAG programar.
    project_dir : Path
        Caminho do diretório do projeto Quartus.
    mif_path : Path
        O .mif com que inicializar a memória de instruções.

    Raises
    ------
    subprocess.CalledProcessError
        A compilação do Quartus ou a programação falhou.
    """
    quartus_program.full_reconfigure(
        project=quartus_program.QuartusProject(
            hardware_name=link.hardware_name,
            project_dir=project_dir,
            project_name=cfg["quartus"]["project_name"],
            sof_file=cfg["quartus"]["sof_file"],
            stale_cache_dirs=cfg["quartus"]["stale_cache_dirs"],
        ),
        rom=quartus_program.MifInit(
            target=cfg["quartus"]["instr_mif_target"],
            path=mif_path,
            emulated=tuple(instruction_images.emulated_of(cfg)),
            origin=int(view(cfg, "memory", InstrOrigin).instr_origin or 0),
        ),
    )


def full_reconfigure_entry(
    cfg: dict[str, Any],
    link: JtagLink,
    entry: dict[str, Any],
    root: Path,
    project_dir: Path,
) -> None:
    """Extrai de cfg/entry os argumentos de full_reconfigure.

    São os argumentos de quartus_program.full_reconfigure.

    É um adaptador fino para que os chamadores não precisem fazer isso.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto: usa
        quartus.project_name/sof_file/instr_mif_target/
        stale_cache_dirs.
    link : JtagLink
        Qual cabo/chip JTAG programar.
    entry : dict of {str: Any}
        Uma entrada do manifesto: usa "mif" (caminho relativo a root)
        como conteúdo da memória de instruções a embutir.
    root : Path
        O diretório raiz do projeto consumidor; entry["mif"] é relativo
        a ele.
    project_dir : Path
        Caminho do diretório do projeto Quartus.

    Returns
    -------
    None
    """
    generate = cfg["quartus"].get("generate")
    if generate:
        board_generate.build(
            board_generate.request_from_config(
                root, generate, overrides=overrides_of(cfg)
            )
        )
    reconfigure_with_rom(cfg, link, project_dir, root / entry["mif"])
