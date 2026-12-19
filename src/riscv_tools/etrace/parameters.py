"""Os tamanhos e modos do codificador que o decodificador repete."""

from typing import Any, NamedTuple

from riscv_tools.trace_common.settings import TraceSettings


class EncoderParameters(NamedTuple):
    """O que o decodificador sabe do codificador.

    Os padrões são os do hart RV32 com M e U. O pacote de apoio do
    trace troca os modos e os tamanhos que ele informa.

    Parameters
    ----------
    address_width : int
        `iaddress_width_p`.
    address_lsb : int
        `iaddress_lsb_p`.
    privilege_width : int
        `privilege_width_p`.
    ecause_width : int
        `ecause_width_p`.
    context_width : int
        `context_width_p`; 0 sem contexto.
    time_width : int
        `time_width_p`; 0 sem tempo.
    f0s_width : int
        Largura do subformato do formato 0.
    return_stack_size : int
        Expoente da pilha de retorno.
    call_counter_size : int
        Expoente do contador de chamadas.
    bpred_size : int
        Expoente do preditor de desvios.
    cache_size : int
        Expoente do cache de destinos.
    iret_extension : bool
        Extensão de retorno implícito da versão 2.1 (`irets`).
    full_address : bool
        Endereços inteiros em vez de diferença.
    implicit_return : bool
        Retorno implícito ligado.
    implicit_exception : bool
        O endereço do tratador é omitido.
    sequential_jump : bool
        Saltos inferíveis em sequência ligados.
    branch_prediction : bool
        Preditor de desvios ligado.
    jump_target_cache : bool
        Cache de destinos ligado.
    resync_disabled : bool
        Sincronização periódica desligada.
    trap_vector : int or None
        `mtvec`, necessário na exceção implícita.
    reference_support : bool
        Lê o pacote de apoio do modelo de referência da especificação.
    """

    address_width: int = 32
    address_lsb: int = 1
    privilege_width: int = 2
    ecause_width: int = 5
    context_width: int = 0
    time_width: int = 0
    f0s_width: int = 0
    return_stack_size: int = 0
    call_counter_size: int = 0
    bpred_size: int = 0
    cache_size: int = 0
    iret_extension: bool = True
    full_address: bool = False
    implicit_return: bool = False
    implicit_exception: bool = False
    sequential_jump: bool = False
    branch_prediction: bool = False
    jump_target_cache: bool = False
    resync_disabled: bool = False
    trap_vector: int | None = None
    reference_support: bool = False


def from_settings(settings: TraceSettings, xlen: int) -> EncoderParameters:
    """Monta os tamanhos a partir do `platform.yaml`.

    Parameters
    ----------
    settings : TraceSettings
        O trace da plataforma.
    xlen : int
        32 ou 64.

    Returns
    -------
    EncoderParameters
        Os tamanhos, com os modos opcionais que o hardware tem.
    """
    counter = settings.return_mode == "COUNTER"
    stack = settings.return_mode in ("PARTIAL", "FULL")
    return EncoderParameters(
        address_width=xlen,
        address_lsb=1 if settings.compressed else 2,
        context_width=settings.context_bits,
        time_width=settings.time_bits,
        f0s_width=int(settings.bpred_bits > 0 and settings.jtc_bits > 0),
        return_stack_size=settings.return_stack if stack else 0,
        call_counter_size=settings.return_stack if counter else 0,
        bpred_size=settings.bpred_bits,
        cache_size=settings.jtc_bits,
        implicit_return=settings.return_mode != "NONE",
        branch_prediction=settings.bpred_bits > 0,
        jump_target_cache=settings.jtc_bits > 0,
    )


def _boolean(text: str) -> bool:
    """Lê `true` ou `false`."""
    if text not in ("true", "false"):
        raise ValueError(f"expected true or false, not {text!r}")
    return text == "true"


def override(
    found: EncoderParameters, name: str, text: str
) -> EncoderParameters:
    """Troca um parâmetro por um valor da linha de comando.

    Parameters
    ----------
    found : EncoderParameters
        Os parâmetros atuais.
    name : str
        O campo, com hífens no lugar de sublinhados.
    text : str
        O valor.

    Returns
    -------
    EncoderParameters
        Os parâmetros com o campo trocado.

    Raises
    ------
    ValueError
        O campo não existe ou o valor não serve.
    """
    field = name.replace("-", "_")
    if field not in EncoderParameters._fields:
        raise ValueError(f"unknown trace option {name}")
    current = getattr(EncoderParameters(), field)
    flag = isinstance(current, bool)
    values: dict[str, Any] = found._asdict()
    values[field] = _boolean(text) if flag else int(text, 0)
    return EncoderParameters(**values)
