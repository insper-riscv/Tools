"""Modelo interno de uma entidade VHDL, do qual o IP-XACT é montado.

O modelo guarda o que o `ipxact:component` precisa e nada mais, ou seja,
os generics como parâmetros, as portas com os limites de vetor como
expressões desses parâmetros e os comentários de documentação.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Generic:
    """Um generic de entidade, que vira um parâmetro do componente.

    Parameters
    ----------
    name : str
        O nome do generic como escrito no VHDL.
    vhdl_type : str
        O nome do seu tipo VHDL (`natural`, `boolean`, ...).
    default : str or None
        O valor padrão como expressão dos outros generics, None quando o
        VHDL não dá nenhum.
    description : str
        O comentário acima da declaração.
    minimum : int or None
        O limite inferior do subtype, quando há um.
    maximum : int or None
        O limite superior do subtype, quando há um.
    vectors : tuple of (str, str)
        Os limites (left, right) quando o generic é um vetor de bits.
    """

    name: str
    vhdl_type: str
    default: str | None
    description: str
    minimum: int | None = None
    maximum: int | None = None
    vectors: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Port:
    """Uma porta de entidade, que vira uma wire port do componente.

    Parameters
    ----------
    name : str
        O nome da porta como escrito no VHDL.
    direction : str
        `in`, `out` ou `inout`.
    type_name : str
        O type mark VHDL (`std_logic`, `std_logic_vector`, ...).
    vectors : tuple of (str, str)
        Os limites (left, right) de cada dimensão do array como
        expressões dos generics, vazio para um escalar.
    description : str
        O comentário acima da declaração.
    type_definition : str
        O package que declara o tipo (`ieee.std_logic_1164.all`).
    fields : tuple of Port
        Os campos de uma porta record (ou dos records de um array), cada
        um sem direção própria, vazio para uma wire port.
    """

    name: str
    direction: str
    type_name: str
    vectors: tuple[tuple[str, str], ...]
    description: str
    type_definition: str = ""
    fields: tuple[Port, ...] = ()


@dataclass(frozen=True)
class Entity:
    """Uma entidade lida do VHDL.

    Parameters
    ----------
    name : str
        O nome da entidade.
    source : str
        O arquivo que a declara, relativo à raiz do repositório.
    generics : tuple of Generic
        Os generics na ordem de declaração.
    ports : tuple of Port
        As portas na ordem de declaração.
    description : str
        A linha de resumo do cabeçalho do arquivo.
    """

    name: str
    source: str
    generics: tuple[Generic, ...]
    ports: tuple[Port, ...]
    description: str


class ExtractError(ValueError):
    """Construção VHDL que a extração não sabe passar para IP-XACT."""
