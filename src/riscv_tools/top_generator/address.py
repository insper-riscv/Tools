"""Escreve o endereço de um chip a partir do endereço do SoC."""


def minus(signal: str, delta: int) -> str:
    """Escreve o endereço menos uma constante de 32 bits.

    A constante é escrita em hexadecimal porque uma base alta não cabe
    num `natural` do VHDL.

    Parameters
    ----------
    signal : str
        O sinal de 32 bits.
    delta : int
        O que tirar dele; negativo soma.

    Returns
    -------
    str
        A expressão VHDL; o próprio sinal quando `delta` é 0.
    """
    if not delta:
        return signal
    sign = "-" if delta > 0 else "+"
    return (
        f"std_logic_vector(unsigned({signal}) {sign} "
        f'unsigned\'(x"{abs(delta):08X}"))'
    )
