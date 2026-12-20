"""Reconhece as falhas de JTAG e cabo que nenhuma repetição resolve."""

import subprocess

# Trechos do texto de erro real do Quartus/jtagd que significam que a
# própria cadeia JTAG ou o cabo está inacessível, nunca que o projeto se
# comportou mal ou que o teste falhou. São comparados, sem diferenciar
# maiúsculas de minúsculas, com o stdout e o stderr de um
# CalledProcessError.
_HARDWARE_FAILURE_SIGNATURES = (
    "can't scan jtag chain",
    "jtag chain broken",
    "unable to read device chain",
    "programming hardware cable not detected",
    "hardware is not found",
    "no editable memory instance",
    "error when scanning hardware",
)


class NeedsHumanInterventionError(Exception):
    """Uma falha de JTAG/hardware que nenhuma repetição resolve.

    Levantada por _run_with_recovery quando o texto de erro de um
    subprocesso que falhou corresponde a uma assinatura conhecida de
    "placa ou cabo inacessível". Um tempo esgotado comum de teste, em
    que toda operação JTAG teve sucesso, não é uma dessas, pois pode ser
    um bug real da CPU ou do teste. run_suite a captura, salva o
    progresso e para, porque não resta nada a tentar além de uma pessoa
    desligar e ligar a placa.
    """


def _is_hardware_failure(exc: subprocess.CalledProcessError) -> bool:
    """Verifica se exc corresponde a uma falha conhecida de JTAG/cabo.

    A assinatura é procurada apenas na saída da própria exc.

    Parameters
    ----------
    exc : subprocess.CalledProcessError
        Uma falha de jtag.link.run/run_tcl ou de
        quartus_program._run_captured; os dois agora sempre preenchem
        .stdout/.stderr com texto real (ver as próprias docstrings).

    Returns
    -------
    bool
        True se o stdout+stderr de exc contém uma das
        _HARDWARE_FAILURE_SIGNATURES; os níveis de repetição deste teste
        estão esgotados, e tentar mais tarde também não ajudaria sem que
        uma pessoa desligue e ligue a placa antes. False para qualquer
        outra falha (por exemplo, uma saída diferente de zero com saída
        diferente ou sem saída), tratada como falha comum de teste, que
        não justifica parar a suíte inteira.
    """
    text = f"{exc.stdout or ''}\n{exc.stderr or ''}".lower()
    return any(sig in text for sig in _HARDWARE_FAILURE_SIGNATURES)


def raise_if_hardware_failure(exc: subprocess.CalledProcessError) -> None:
    """Relança exc como NeedsHumanInterventionError, se parecer uma.

    Caso contrário, não faz nada. A classificação está em
    _is_hardware_failure.
    """
    if _is_hardware_failure(exc):
        raise NeedsHumanInterventionError(str(exc)) from exc
