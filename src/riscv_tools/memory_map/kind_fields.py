"""Os campos dos tipos externos que viram generics.

Cada campo de uma entrada de `peripherals` é o generic de uma entidade
de `Peripherals` com o mesmo nome. O registro de tipos
(`riscv_tools.memory_map.kinds`) os lista com os auxiliares abaixo, e o
leitor das entradas e o top gerado leem os tipos daqui.

Os tipos são os que um generic pode receber.

- `int` é um número natural ou positivo (`minimum`, e `maximum` quando
  não é zero, o limitam).
- `bool` é um booleano.
- `choice` é uma das `choices`, escrita como string VHDL.
- `hex` é uma cadeia de dígitos hexadecimais, um múltiplo de quatro
  deles (um registrador e um valor para cada quatro), escrita como
  string VHDL.
- `addr7` é um endereço I2C de 7 bits, escrito como cadeia de bits.
"""

from dataclasses import dataclass

TYPES = ("int", "bool", "choice", "hex", "addr7")
ADDR7_MAX = 127
HEX_GROUP = 4


@dataclass(frozen=True)
class Limits:
    """A faixa do valor de um campo `int`.

    Parameters
    ----------
    minimum : int
        O menor valor de um `int` (1 para um generic `positive`).
    maximum : int
        O maior valor de um `int`; zero para sem limite.
    """

    minimum: int = 0
    maximum: int = 0


@dataclass(frozen=True)
class FieldSpec:
    """Um campo de uma entrada de `peripherals`, escrito como generic.

    Parameters
    ----------
    name : str
        A chave da entrada.
    type : str
        Um dos `TYPES`.
    generic : str
        O generic da entidade que recebe o valor.
    group : str
        A parte da entidade a que o campo pertence (`mac`, `mdio`),
        vazio para um campo sem parte.
    limits : Limits
        O menor e o maior valor de um `int`; as propriedades `minimum` e
        `maximum` os leem.
    choices : tuple of str
        Os valores de um `choice`.
    only : tuple of str
        As entidades (chaves das variantes) que têm o generic; vazio
        quando toda entidade do tipo o tem.
    """

    name: str
    type: str
    generic: str
    group: str = ""
    limits: Limits = Limits()
    choices: tuple[str, ...] = ()
    only: tuple[str, ...] = ()

    @property
    def minimum(self) -> int:
        """Dá o menor valor de um `int`."""
        return self.limits.minimum

    @property
    def maximum(self) -> int:
        """Dá o maior valor de um `int`; zero para sem limite."""
        return self.limits.maximum


def ints(
    names: str, minimum: int = 0, only: tuple[str, ...] = ()
) -> tuple[FieldSpec, ...]:
    """Escreve campos inteiros cujo generic tem o nome do campo.

    Parameters
    ----------
    names : str
        Os nomes, separados por espaços.
    minimum : int
        O menor valor (1 para um generic `positive`).
    only : tuple of str
        As entidades que têm os generics.

    Returns
    -------
    tuple of FieldSpec
        Um campo para cada nome.
    """
    return tuple(
        FieldSpec(n, "int", n, limits=Limits(minimum), only=only)
        for n in names.split()
    )


def ranged(name: str, minimum: int, maximum: int) -> FieldSpec:
    """Escreve um campo inteiro com os dois limites.

    Parameters
    ----------
    name : str
        O campo e o generic.
    minimum : int
        O menor valor.
    maximum : int
        O maior valor.

    Returns
    -------
    FieldSpec
        O campo.
    """
    return FieldSpec(name, "int", name, limits=Limits(minimum, maximum))


def bools(names: str, only: tuple[str, ...] = ()) -> tuple[FieldSpec, ...]:
    """Escreve campos booleanos cujo generic tem o nome do campo.

    Parameters
    ----------
    names : str
        Os nomes, separados por espaços.
    only : tuple of str
        As entidades que têm os generics.

    Returns
    -------
    tuple of FieldSpec
        Um campo para cada nome.
    """
    return tuple(FieldSpec(n, "bool", n, only=only) for n in names.split())
