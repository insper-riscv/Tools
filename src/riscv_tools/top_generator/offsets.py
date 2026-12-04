"""Desconta de um endereço o começo do armazenamento de uma memória."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Offset:
    """O sinal que um backend liga no lugar de um endereço.

    Parameters
    ----------
    name : str
        O sinal a ligar.
    base : str
        O literal VHDL do endereço que o zero do sinal tem.
    signals : list of str
        A declaração, vazia quando o sinal é o próprio endereço.
    body : str
        A atribuição, vazia no mesmo caso.
    """

    name: str
    base: str
    signals: list[str]
    body: str


def offset(source: str, name: str, amount: int) -> Offset:
    """Escreve o endereço descontado de uma quantia.

    Parameters
    ----------
    source : str
        O sinal do endereço, de 32 bits.
    name : str
        O nome do sinal descontado.
    amount : int
        Os bytes a tirar; com zero nada é escrito.

    Returns
    -------
    Offset
        O sinal a ligar, a declaração e a atribuição.
    """
    if not amount:
        return Offset(source, "(others => '0')", [], "")
    literal = f'x"{amount:08X}"'
    return Offset(
        name,
        literal,
        [f"\tsignal {name} : std_logic_vector(31 downto 0);"],
        f"\t{name} <= std_logic_vector(unsigned({source}) - "
        f"unsigned'({literal}));\n\n",
    )
