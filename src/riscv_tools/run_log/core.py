"""Rotaciona e duplica a saída do console num histórico por tipo.

Cada invocação de `riscv-tools run`, `sim` e `certify` também escreve
tudo o que imprime em <root>/<run_log.logs_dir>/<kind>/latest.log e
arquiva o log anterior, de modo que uma execução em andamento pode ser
acompanhada com `tail -f` e as execuções antigas continuam disponíveis.
"""

import atexit
import contextlib
import datetime
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import IO, cast

from riscv_tools.process import start_tool

# Escrita por start() abaixo como a primeira linha de latest.log e lida
# de volta por _rotate() na PRÓXIMA vez que start() rodar para o mesmo
# tipo, para que um latest.log antigo seja arquivado com o horário em
# que de fato começou (e não, digamos, o horário em que a rotação
# aconteceu); nada registrava isso antes de este módulo existir.
_START_LINE_RE = re.compile(r"^# run started (\S+)\s*$")
# Seguro para o sistema de arquivos (sem ':') e ordenável, usado no nome
# do arquivo arquivado, independente do formato ISO-8601 que a linha de
# cabeçalho usa (mantido legível ali, já que nada a interpreta de volta
# além desta mesma expressão regular).
_FS_TIMESTAMP_FMT = "%Y%m%d_%H%M%S"
_TEE_WAIT_S = 10.0


def _rotate(latest: Path) -> Path | None:
    """Arquiva um latest.log existente com o horário registrado nele.

    Parameters
    ----------
    latest : Path
        Caminho do latest.log de um tipo, que pode existir ou não.

    Returns
    -------
    Path or None
        O caminho novo do arquivo arquivado, ou None se latest não
        existia (nada a rotacionar).
    """
    if not latest.is_file():
        return None

    stamp = None
    try:
        with latest.open(encoding="utf-8", errors="replace") as f:
            first_line = f.readline()
        match = _START_LINE_RE.match(first_line)
        if match:
            stamp = datetime.datetime.fromisoformat(match.group(1)).strftime(
                _FS_TIMESTAMP_FMT
            )
    except OSError, ValueError:
        stamp = None

    if stamp is None:
        stamp = datetime.datetime.fromtimestamp(
            latest.stat().st_mtime
        ).strftime(_FS_TIMESTAMP_FMT)

    target = latest.with_name(f"{stamp}.log")
    suffix = 1
    while target.exists():
        target = latest.with_name(f"{stamp}_{suffix}.log")
        suffix += 1

    latest.rename(target)
    return target


def _spawn_tee(latest: Path) -> subprocess.Popen[bytes]:
    """Inicia o tee que acrescenta a saída da execução a latest.

    O processo sobrevive a esta chamada de propósito, então é devolvido
    em vez de ser gerenciado por um bloco with; `_close_tee` o encerra.

    Parameters
    ----------
    latest : Path
        O arquivo de log ao qual o tee acrescenta.

    Returns
    -------
    subprocess.Popen
        O tee em execução, com um pipe na entrada padrão.
    """
    return start_tool(["tee", "-a", str(latest)], stdin=subprocess.PIPE)


def _close_tee(tee: subprocess.Popen[bytes], saved: dict[int, int]) -> None:
    """Devolve as saídas e espera o tee escrever o restante.

    Parameters
    ----------
    tee : subprocess.Popen
        O processo iniciado por `_spawn_tee`.
    saved : dict of {int: int}
        Cada descritor redirecionado e a cópia de para onde ele
        apontava.
    """
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError, ValueError):
            stream.flush()
    for target, original in saved.items():
        os.dup2(original, target)
        os.close(original)
    if tee.stdin is not None:
        tee.stdin.close()
    # Um filho que sobrou ainda segura o pipe: o tee fica para gravar o
    # que ele escrever, em vez de ser encerrado.
    with contextlib.suppress(subprocess.TimeoutExpired):
        tee.wait(timeout=_TEE_WAIT_S)


def start(root: Path, kind: str, logs_dir: str = "logs") -> Path:
    """Rotaciona o latest.log de um tipo, abre um novo e duplica nele.

    Chame uma vez, perto do começo de um subcomando da CLI. Tudo o que
    for impresso no resto do processo, inclusive a saída de
    subprocessos, vai para o terminal e para o arquivo de log retornado,
    como `2>&1 | tee arquivo`. Ela duplica os descritores de arquivo
    sobre um subprocesso `tee` em vez de reatribuir sys.stdout, de modo
    que os processos filhos que herdam os descritores também são
    capturados. Isso é desfeito quando o processo termina, que espera o
    `tee` terminar o arquivo.

    Parameters
    ----------
    root : Path
        O diretório raiz do projeto consumidor.
    kind : str
        A qual histórico de logs esta execução pertence, por convenção
        "real" (cmd_run), "sim" (cmd_sim) ou "certification"
        (cmd_certify), um subdiretório de logs_dir para cada um, mas
        qualquer texto é aceito (vira o nome desse subdiretório).
    logs_dir : str, optional
        Caminho (relativo a root) que guarda um subdiretório por tipo
        (run_log.logs_dir no config.yaml, padrão "logs").

    Returns
    -------
    Path
        Caminho do <root>/<logs_dir>/<kind>/latest.log novo em que a
        saída desta execução está sendo escrita (já contém o cabeçalho
        de uma linha desta função quando ela retorna).
    """
    kind_dir = Path(root) / logs_dir / kind
    kind_dir.mkdir(parents=True, exist_ok=True)

    latest = kind_dir / "latest.log"
    archived = _rotate(latest)
    if archived is not None:
        print(f"run_log: archived previous {kind} run as {archived.name}")

    started_at = datetime.datetime.now().astimezone().isoformat()
    latest.write_text(f"# run started {started_at}\n")
    print(f"run_log: this run's full output is also being written to {latest}")

    sys.stdout.flush()
    sys.stderr.flush()
    tee = _spawn_tee(latest)
    tee_stdin = cast(IO[bytes], tee.stdin)
    targets = (sys.stdout.fileno(), sys.stderr.fileno())
    saved = {target: os.dup(target) for target in targets}
    for target in targets:
        os.dup2(tee_stdin.fileno(), target)
    atexit.register(_close_tee, tee, saved)

    return latest
