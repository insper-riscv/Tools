"""Sobe pelos níveis de recuperação quando um teste esgota o tempo."""

import subprocess
import time
from pathlib import Path
from typing import Any

from riscv_tools import (
    htif,
    quartus_program,
)
from riscv_tools.jtag import JtagLink
from riscv_tools.orchestrator.failure import raise_if_hardware_failure
from riscv_tools.orchestrator.jtag_run import (
    full_reconfigure_entry,
    run_test_via_jtag,
)


def run_with_recovery(
    cfg: dict[str, Any],
    link: JtagLink,
    entry: dict[str, Any],
    root: Path,
    project_dir: Path,
) -> int | None:
    """Executa entry por JTAG, subindo os níveis quando o tempo acaba.

    Cada nível só é tentado se o anterior não obteve resultado no
    tohost:

    1. Um reinício leve, que recarrega a memória de instruções e escreve
       o fromhost de novo.
    2. Uma reprogramação simples a partir do .sof existente, cerca de
       10 s em vez dos minutos de uma compilação completa; o projeto não
       muda entre os testes, então recompilar daria o mesmo bitstream.
    3. Uma recompilação completa seguida de reprogramação, só se o nível
       2 falhou porque o .sof não existe (FileNotFoundError); recompilar
       não conserta uma cadeia JTAG fora do ar.

    Levanta NeedsHumanInterventionError assim que o texto da falha de um
    nível corresponde a uma assinatura conhecida de hardware ou cabo
    (ver _is_hardware_failure), já que nenhum nível automático se
    recupera dessas. Qualquer outra falha, ou um tempo esgotado sem erro
    de subprocesso, passa para o nível seguinte; quando todos falham,
    retorna None.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; ver run_test_via_jtag e
        full_reconfigure_entry para os campos usados, além de
        quartus.program_wait_seconds (espera após a reconfiguração do
        nível 3).
    link : JtagLink
        Qual cabo/chip JTAG usar.
    entry : dict of {str: Any}
        Uma entrada do manifesto: usa "name", "march", "kind",
        "timeout_s", "mif" (ver
        run_test_via_jtag/full_reconfigure_entry).
    root : Path
        O diretório raiz do projeto consumidor; entry["mif"] é relativo
        a ele.
    project_dir : Path
        Caminho do diretório do projeto Quartus, usado só pelos níveis
        2/3.

    Returns
    -------
    int or None
        A palavra baixa do tohost (1 para aprovação, (code << 1) | 1
        para falha), ou None se todos os níveis não conseguiram obtê-la
        sem nunca topar com uma assinatura reconhecida de falha de
        hardware.

    Raises
    ------
    NeedsHumanInterventionError
        A falha de subprocesso de um nível correspondeu a uma assinatura
        conhecida de JTAG/cabo; ver _is_hardware_failure.
    """
    name = entry["name"]

    # Uma cadeia JTAG que já está fora do ar quando este teste começa
    # (por exemplo, porque o recurso do teste anterior nunca trouxe a
    # placa de volta) falha na hora, antes de começar qualquer consulta.
    value = _try_jtag(cfg, link, entry, root)
    if value is not None:
        return value

    # Nível 1: reinício leve e barato. Uma recompilação do nível 3 deixa
    # o núcleo rodando sem supervisão enquanto o `quartus_sh --flow
    # compile` leva minutos, o que pode piorar as coisas antes mesmo de
    # o caminho caro ser tentado.
    print(
        f"{name}: no tohost result after {entry['timeout_s']}s; "
        "retrying a soft restart (rewrite the "
        "instructions + write fromhost) once "
        "before trying a plain reprogram"
    )
    value = _try_jtag(cfg, link, entry, root)
    if value is not None:
        return value

    # Nível 2: reprogramação simples, sem recompilar.
    print(
        f"{name}: still no tohost result after a soft restart; "
        "trying a plain reprogram (existing .sof, no recompile)"
    )
    value, sof_missing = _try_reprogram(cfg, link, entry, root, project_dir)
    if value is not None:
        return value

    if not sof_missing:
        print(
            f"{name}: still no tohost result after a plain reprogram, "
            "with no recognized hardware-failure signature in any "
            "output so far, reporting this as a timeout rather than "
            "assuming the board is wedged (a full recompile would just "
            "reprogram the identical bitstream anyway)."
        )
        return None

    # Nível 3: recompilação completa + reprogramação, só quando não há
    # .sof.
    print(
        f"{name}: still no tohost result, and no .sof exists to "
        "reprogram from, falling back to a full recompile+reprogram, "
        "which this specific case actually needs"
    )
    return _try_recompile(cfg, link, entry, root, project_dir)


def _try_jtag(
    cfg: dict[str, Any], link: JtagLink, entry: dict[str, Any], root: Path
) -> int | None:
    """Executa entry por JTAG uma vez.

    Returns
    -------
    int or None
        A palavra baixa do tohost, ou None se o teste nunca respondeu.

    Raises
    ------
    NeedsHumanInterventionError
        A falha corresponde a uma assinatura conhecida de hardware ou
        cabo.
    """
    try:
        return run_test_via_jtag(cfg, link, entry, root)
    except subprocess.CalledProcessError as exc:
        raise_if_hardware_failure(exc)
        return None
    except TimeoutError as exc:
        # Um núcleo preso não toma o programador da NOR; o nível 2 o
        # reinicia.
        print(f"{entry['name']}: {exc}")
        return None


def _try_reprogram(
    cfg: dict[str, Any],
    link: JtagLink,
    entry: dict[str, Any],
    root: Path,
    project_dir: Path,
) -> tuple[int | None, bool]:
    """Reprograma a partir do .sof existente (nível 2) e executa entry.

    Um .sof ausente significa que o nível 3 pode ajudar; um quartus_pgm
    que falhou sem ser uma falha de hardware conhecida é um tempo
    esgotado comum.

    Returns
    -------
    tuple of (int or None, bool)
        A palavra baixa do tohost, e se o .sof estava ausente.

    Raises
    ------
    NeedsHumanInterventionError
        A falha corresponde a uma assinatura conhecida de hardware ou
        cabo.
    """
    try:
        quartus_program.program_only(
            hardware_name=link.hardware_name,
            project_dir=project_dir,
            sof_file=cfg["quartus"]["sof_file"],
        )
        # Um pedido deixado na memória de dados é atendido assim que o
        # núcleo reinicia; ele termina antes de a memória de dados
        # receber o próximo.
        time.sleep(cfg["quartus"]["program_wait_seconds"])
        return run_test_via_jtag(cfg, link, entry, root), False
    except FileNotFoundError:
        return None, True
    except subprocess.CalledProcessError as exc:
        raise_if_hardware_failure(exc)
        return None, False
    except TimeoutError as exc:
        print(f"{entry['name']}: {exc}")
        return None, False


def _try_recompile(
    cfg: dict[str, Any],
    link: JtagLink,
    entry: dict[str, Any],
    root: Path,
    project_dir: Path,
) -> int | None:
    """Recompila, reprograma e executa entry (nível 3).

    Returns
    -------
    int or None
        A palavra baixa do tohost, ou None se a recompilação falhou ou o
        teste não terminou a tempo.

    Raises
    ------
    NeedsHumanInterventionError
        A falha corresponde a uma assinatura conhecida de hardware ou
        cabo.
    """
    try:
        full_reconfigure_entry(cfg, link, entry, root, project_dir)
        wait_s = cfg["quartus"]["program_wait_seconds"]
        print(f"Waiting {wait_s}s for the program to run ...")
        time.sleep(wait_s)
        return _poll_tohost(cfg, link, entry["timeout_s"])
    except subprocess.CalledProcessError as exc:
        raise_if_hardware_failure(exc)
        print(f"{entry['name']}: full recompile+reprogram failed too ({exc})")
        return None


def _poll_tohost(
    cfg: dict[str, Any], link: JtagLink, timeout_s: float
) -> int | None:
    """Consulta o tohost até o teste terminar.

    Returns
    -------
    int or None
        A palavra baixa do tohost, ou None se timeout_s se esgotar
        antes.
    """
    poll_s = cfg["quartus"]["poll_interval_seconds"]
    deadline = time.monotonic() + timeout_s
    while True:
        value = htif.read_tohost_configured(link, cfg)
        if htif.is_done(value):
            return value
        if time.monotonic() >= deadline:
            return None
        time.sleep(poll_s)
