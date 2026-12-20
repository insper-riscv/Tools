"""O estado e as opções compartilhados pelas execuções de uma suíte."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_tools.jtag import JtagLink


@dataclass(frozen=True)
class RunContext:
    """O estado de orquestração compartilhado pelos testes de uma suíte.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto.
    link : JtagLink
        Qual cabo/chip JTAG usar.
    build_dir : Path
        Diretório em que os dumps da RAM são gravados.
    root : Path
        O diretório raiz do projeto consumidor.
    project_dir : Path
        Caminho do diretório do projeto Quartus.
    """

    cfg: dict[str, Any]
    link: JtagLink
    build_dir: Path
    root: Path
    project_dir: Path


@dataclass(frozen=True)
class SuiteOptions:
    """Os comportamentos opcionais de run_suite.

    Parameters
    ----------
    reconfigure : bool, optional
        Se True (o padrão), compila e programa a placa uma vez antes de
        executar qualquer teste. Se False, presume que a placa JÁ está
        corretamente programada; use só quando tiver certeza, pois um
        palpite errado parece com todos os testes esgotando o tempo.
    results_path : Path, optional
        Se for dado, grava os resultados aqui como JSON
        ({nome_do_teste: passou}) depois de cada teste. None (o padrão)
        não persiste nada.
    results_so_far : dict of {str: bool}, optional
        Resultados de uma invocação anterior interrompida, que cobrem
        entradas que NÃO estão no manifesto desta chamada, mesclados no
        dicionário retornado e em results_path.
    wait_for_hardware : bool, optional
        Se False (o padrão), um NeedsHumanInterventionError para a
        suíte. Se True, bloqueia até a cadeia JTAG voltar a ficar
        saudável e então repete o passo que falhou.
    durations : dict of {str: float}, optional
        Se for dado, é alterado no próprio objeto com os segundos de
        relógio de cada teste efetivamente executado.
    skip_recompile : bool, optional
        Só tem sentido quando reconfigure é True. Se True, o passo
        inicial é quartus_program.program_only (reprogramar o .sof já
        gerado) em vez de uma recompilação completa. Só é seguro quando
        o código VHDL não mudou desde que aquele .sof foi gerado.
    """

    reconfigure: bool = True
    results_path: Path | None = None
    results_so_far: dict[str, bool] | None = None
    wait_for_hardware: bool = False
    durations: dict[str, float] | None = None
    skip_recompile: bool = False
