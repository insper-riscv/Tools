"""Executa um manifesto inteiro na placa, com retomada e espera."""

import json
import subprocess
import time
from collections.abc import Callable
from functools import partial
from typing import Any

from riscv_tools import (
    display,
    quartus_program,
)
from riscv_tools.jtag import jtag_chain_healthy
from riscv_tools.orchestrator.context import RunContext, SuiteOptions
from riscv_tools.orchestrator.failure import (
    NeedsHumanInterventionError,
    raise_if_hardware_failure,
)
from riscv_tools.orchestrator.jtag_run import full_reconfigure_entry
from riscv_tools.orchestrator.runner import run_one

# Frequência com que o modo wait_for_hardware de run_suite consulta o
# `jtagconfig` enquanto está bloqueado esperando que uma pessoa conserte
# fisicamente a placa.
_HARDWARE_WAIT_POLL_S = 5.0


def _wait_for_hardware_healthy(
    poll_interval_s: float = _HARDWARE_WAIT_POLL_S,
) -> None:
    """Bloqueia até a cadeia JTAG se recuperar.

    Consulta jtag.jtag_chain_healthy. Roda depois da mensagem de um
    NeedsHumanInterventionError, só quando run_suite recebeu
    wait_for_hardware=True, para que a pessoa que conserta a placa
    (normalmente desligando e ligando) possa acompanhar este processo em
    vez de invocá-lo de novo.

    Parameters
    ----------
    poll_interval_s : float, optional
        Segundos entre as verificações do `jtagconfig`. O padrão é
        _HARDWARE_WAIT_POLL_S.

    Returns
    -------
    None
        Assim que jtag_chain_healthy() retornar True.
    """
    while not jtag_chain_healthy():
        time.sleep(poll_interval_s)
    print("jtagconfig reports the chain is healthy again; resuming.")


def run_suite(
    ctx: RunContext,
    manifest: list[dict[str, Any]],
    options: SuiteOptions | None = None,
) -> dict[str, bool]:
    """Executa no hardware real todos os testes de manifest.

    Compila e programa a placa uma vez e depois executa cada entrada com
    run_one, em ordem. Para (sem levantar exceção) quando um teste
    levanta NeedsHumanInterventionError. Com options.results_path, cada
    resultado é salvo assim que é conhecido, de modo que uma execução
    interrompida pode ser retomada.

    Parameters
    ----------
    ctx : RunContext
        O estado compartilhado.
    manifest : list of dict of {str: Any}
        Os testes a executar; não pode ser vazio. Com
        options.reconfigure, a memória de instruções de manifest[0] é
        embutida na compilação inicial.
    options : SuiteOptions, optional
        Os comportamentos opcionais. None equivale a SuiteOptions().

    Returns
    -------
    dict of {str: bool}
        {nome_do_teste: passou}, incluindo options.results_so_far. Menos
        entradas do que results_so_far mais manifest significa que a
        execução parou.

    Raises
    ------
    ValueError
        manifest está vazio.
    """
    if not manifest:
        raise ValueError("Manifest is empty; nothing to run")
    suite = _SuiteRun(ctx, manifest, options or SuiteOptions())
    if suite.options.reconfigure and not suite.reconfigure():
        return suite.results
    suite.run_entries()
    return suite.results


class _SuiteRun:
    """O estado e os passos de uma chamada de run_suite."""

    def __init__(
        self,
        ctx: RunContext,
        manifest: list[dict[str, Any]],
        options: SuiteOptions,
    ) -> None:
        self.ctx = ctx
        self.manifest = manifest
        self.options = options
        self.already_done = len(options.results_so_far or {})
        self.results: dict[str, bool] = dict(options.results_so_far or {})

    def persist(self) -> None:
        """Grava os resultados até agora, se há um caminho informado."""
        path = self.options.results_path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.results, indent=2))

    def handle_hardware_stop(
        self, name: str, exc: NeedsHumanInterventionError
    ) -> bool:
        """Relata uma parada de hardware.

        Sempre persiste o progresso e imprime exc. Com
        wait_for_hardware, bloqueia em _wait_for_hardware_healthy e
        retorna True (repetir o passo que acabou de falhar) em vez de
        False (parar a suíte).

        Parameters
        ----------
        name : str
            O teste (ou passo) que sofreu a falha.
        exc : NeedsHumanInterventionError
            A falha.

        Returns
        -------
        bool
            True se o chamador deve tentar de novo.
        """
        self.persist()
        wait = self.options.wait_for_hardware
        remaining = len(self.manifest) - (
            len(self.results) - self.already_done
        )
        action = (
            "waiting for the board to come back"
            if wait
            else "stopping the suite"
        )
        print(
            f"\n{name}: {action} ({exc})\n"
            f"This needs a physical power-cycle of the board, not "
            f"another retry. {len(self.results)} test(s) done, "
            f"{remaining} remaining (including this one)."
        )
        if not wait:
            print(
                "Once the board is back (`jtagconfig` shows it healthy "
                "again), re-run the exact same command to resume from "
                "here; completed tests won't be re-run."
            )
            return False
        _wait_for_hardware_healthy()
        return True

    def reconfigure(self) -> bool:
        """Compila e programa a placa uma vez, antes de qualquer teste.

        Returns
        -------
        bool
            False se a suíte deve parar por uma falha de hardware.
        """
        print("Compiling and programming the board once ...")
        already_compiled = self.options.skip_recompile
        while True:
            try:
                self._reconfigure_once(already_compiled)
                return True
            except subprocess.CalledProcessError as exc:
                already_compiled = True
                if not self._can_retry(self.manifest[0]["name"], exc):
                    return False

    def _reconfigure_once(self, already_compiled: bool) -> None:
        """Faz uma tentativa da reconfiguração inicial.

        Se uma tentativa anterior terminou o quartus_sh --flow compile,
        o .sof é sabidamente bom: todas as assinaturas de falha de
        hardware vêm do quartus_pgm ou do quartus_stp, que só rodam
        depois da compilação. Então só a reprogramação é repetida, sem
        recompilar de novo o mesmo projeto.

        Parameters
        ----------
        already_compiled : bool
            Se deve apenas reprogramar o .sof existente.
        """
        ctx = self.ctx
        if already_compiled:
            quartus_program.program_only(
                hardware_name=ctx.link.hardware_name,
                project_dir=ctx.project_dir,
                sof_file=ctx.cfg["quartus"]["sof_file"],
            )
        else:
            full_reconfigure_entry(
                ctx.cfg,
                ctx.link,
                self.manifest[0],
                ctx.root,
                ctx.project_dir,
            )

    def _can_retry(
        self, name: str, exc: subprocess.CalledProcessError
    ) -> bool:
        """Classifica a falha de um passo sem níveis de recuperação.

        A reconfiguração inicial e as escritas no display não têm
        níveis: ou a falha corresponde a uma assinatura conhecida de
        JTAG ou cabo e é tratada como nos demais pontos de chamada, ou é
        um problema real de compilação ou de hardware e se propaga.

        Parameters
        ----------
        name : str
            O teste (ou primeiro teste) a que o passo pertence.
        exc : subprocess.CalledProcessError
            A falha.

        Returns
        -------
        bool
            True para tentar de novo, False para parar a suíte.

        Raises
        ------
        subprocess.CalledProcessError
            A própria exc, quando não é uma falha de hardware conhecida.
        """
        try:
            raise_if_hardware_failure(exc)
        except NeedsHumanInterventionError as hi_exc:
            return self.handle_hardware_stop(name, hi_exc)
        raise exc

    def _show(self, name: str, write: Callable[[], object]) -> bool:
        """Escreve no display, repetindo após uma parada de hardware.

        Parameters
        ----------
        name : str
            O teste a que a escrita pertence.
        write : callable
            A escrita.

        Returns
        -------
        bool
            False se a suíte deve parar.
        """
        while True:
            try:
                write()
            except subprocess.CalledProcessError as exc:
                if self._can_retry(name, exc):
                    continue
                return False
            return True

    def run_entries(self) -> None:
        """Executa cada entrada, parando em uma falha de hardware."""
        # Posição, a partir de 1, no manifesto ORIGINAL, e não só no
        # desta invocação (possivelmente retomado e já filtrado). Uma
        # retomada que reiniciasse a contagem do cabeçalho em "[1/N]"
        # informaria menos do que a suíte já avançou e tiraria o sentido
        # de N.
        total = self.already_done + len(self.manifest)
        show = bool(
            self.ctx.cfg.get("orchestrator", {}).get("board_display", False)
        )
        # uma sessão nova começa sem falha; uma retomada mantém o sinal
        # que já tinha
        clear = partial(display.write_fail, self.ctx.link, False)
        first = self.manifest[0]["name"]
        fresh = show and not self.already_done
        if fresh and not self._show(first, clear):
            return
        for i, entry in enumerate(self.manifest, start=self.already_done + 1):
            # o número do programa na sessão, em decimal, nos seis
            # dígitos
            number = partial(
                display.write_display, self.ctx.link, display.encode_test(i)
            )
            if show and not self._show(entry["name"], number):
                return
            if not self._run_entry(entry, (i, total), show):
                return

    def _run_entry(
        self, entry: dict[str, Any], position: tuple[int, int], show: bool
    ) -> bool:
        """Executa uma entrada, repetindo após uma parada, se pedido.

        Parameters
        ----------
        entry : dict of {str: Any}
            A entrada do manifesto.
        position : tuple of (int, int)
            (índice, total) da entrada na suíte inteira.
        show : bool
            Se o display da placa acompanha a suíte.

        Returns
        -------
        bool
            False se a suíte deve parar.
        """
        name = entry["name"]
        while True:
            try:
                passed = run_one(
                    self.ctx,
                    entry,
                    position=position,
                    duration=self.options.durations,
                )
            except NeedsHumanInterventionError as exc:
                if self.handle_hardware_stop(name, exc):
                    continue
                return False
            self.results[name] = passed
            # salvo antes do display, que pode perder o cabo
            self.persist()
            if not show or passed:
                return True
            # o primeiro LED vermelho fica aceso depois que qualquer
            # programa falha
            failed = partial(display.write_fail, self.ctx.link, True)
            return self._show(name, failed)
