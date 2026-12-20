"""Executa a suíte de testes no hardware real.

Compila uma vez e depois, para cada teste, escreve a memória de
instruções por JTAG, pulsa o reinício e consulta o tohost. Se o tohost
de um teste nunca responde dentro do tempo limite, recorre a uma
recompilação completa seguida de reprogramação.
"""

import subprocess
import time
from typing import Any

from riscv_tools import (
    htif,
    mem_validator,
    ram_dump,
    ram_target,
)
from riscv_tools.orchestrator.context import RunContext
from riscv_tools.orchestrator.failure import raise_if_hardware_failure
from riscv_tools.orchestrator.recovery import run_with_recovery


def run_one(
    ctx: RunContext,
    entry: dict[str, Any],
    *,
    position: tuple[int, int] | None = None,
    duration: dict[str, float] | None = None,
) -> bool:
    """Executa um único teste de ponta a ponta.

    Recarrega a memória de instruções por JTAG e consulta o tohost,
    subindo pelos níveis de recuperação de run_with_recovery quando o
    tempo se esgota, e depois compara a memória de dados com o golden no
    caso de um teste "memory". Levanta NeedsHumanInterventionError (o
    dump da RAM incluído) assim que uma falha de JTAG corresponde a uma
    assinatura de hardware conhecida; run_suite a captura e para. Todo o
    resto (um tempo esgotado, ou uma falha de subprocesso com saída não
    reconhecida) volta como um simples False.

    Parameters
    ----------
    ctx : RunContext
        O estado compartilhado: a configuração mesclada do projeto, a
        conexão JTAG, o diretório do dump da RAM deste teste, a raiz do
        projeto e o diretório do projeto Quartus.
    entry : dict of {str: Any}
        Uma entrada do manifesto: usa "name", "march", "kind",
        "timeout_s", "mif" e (nos testes "memory") "golden".
    position : tuple of (int, int), keyword-only, optional
        (índice, total) deste teste na suíte, mostrado como
        "[índice/total]" no cabeçalho impresso. None (o padrão) omite o
        trecho.
    duration : dict of {str: float}, keyword-only, optional
        Se for dado, recebe o tempo de relógio deste teste, em segundos,
        sob a chave entry["name"]. None (o padrão) não registra nada.

    Returns
    -------
    bool
        True se o teste passou (tohost PASS e, quando se aplica, a
        comparação da memória de dados com o golden), False caso
        contrário.
    """
    name = entry["name"]
    position_prefix = f"[{position[0]}/{position[1]}] " if position else ""
    print(
        f"\n=== {position_prefix}{name} ({entry['march']}, {entry['kind']}, "
        f"timeout={entry['timeout_s']}s) ==="
    )
    start = time.monotonic()

    value = run_with_recovery(
        ctx.cfg, ctx.link, entry, ctx.root, ctx.project_dir
    )

    passed = _report_verdict(name, value)
    if entry["kind"] == "memory":
        passed = _check_ram(ctx, entry) and passed

    duration_s = time.monotonic() - start
    print(f"{name}: took {duration_s:.1f}s")
    if duration is not None:
        duration[name] = duration_s
    return passed


def _report_verdict(name: str, value: int | None) -> bool:
    """Imprime o veredito de um teste e retorna se ele passou."""
    if value == htif.PASS:
        print(f"{name}: PASS")
        return True
    if value is not None and htif.is_done(value):
        print(f"{name}: FAIL (code {htif.fail_code(value)})")
        return False
    print(
        f"{name}: TIMEOUT/UNKNOWN (tohost={value}); program may not have "
        "finished"
    )
    return False


def _check_ram(ctx: RunContext, entry: dict[str, Any]) -> bool:
    """Faz o dump da memória de dados e compara com um golden "memory".

    Raises
    ------
    NeedsHumanInterventionError
        O dump falhou com uma assinatura conhecida de hardware ou cabo.
    """
    name = entry["name"]
    golden = ctx.root / entry["golden"]
    try:
        dump_path = ctx.build_dir / f"{name}_ram.mif"
        ram_dump.dump_ram(
            ctx.link,
            ram_target.target_from_config(ctx.cfg, ctx.link),
            dump_path,
            mem_validator.golden_word_offsets(golden),
        )
        return mem_validator.compare(dump_path, golden)
    except subprocess.CalledProcessError as exc:
        raise_if_hardware_failure(exc)
        print(
            f"{name}: data memory "
            f"dump failed ({exc}); can't verify memory content"
        )
        return False
