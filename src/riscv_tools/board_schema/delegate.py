"""Um atributo somente leitura que repassa a um campo de um grupo.

Um registro com muitos campos os guarda em poucos grupos congelados,
para que cada classe tenha poucos atributos, e ainda responde pelo nome
plano de cada campo, pois `board.device` lê `board.identity.device`.
"""

from dataclasses import dataclass
from typing import Any, cast


@dataclass
class Delegate[Value]:
    """O atributo `name` do grupo `group` do dono.

    Parameters
    ----------
    group : str
        O atributo do dono que guarda o grupo.
    name : str or None, optional
        O atributo do grupo. Quando None, é o nome a que este está
        ligado.
    """

    group: str
    name: str | None = None

    def __set_name__(self, _owner: type, name: str) -> None:
        """Adota o nome a que a classe liga este atributo.

        Parameters
        ----------
        _owner : type
            A classe que tem o atributo; o protocolo a passa e ela não
            é usada.
        name : str
            O nome do atributo na classe.
        """
        if self.name is None:
            self.name = name

    def __get__(self, instance: object | None, _owner: type) -> Value:
        """Lê o campo do grupo.

        Parameters
        ----------
        instance : object or None
            O dono, None quando lido pela classe.
        _owner : type
            A classe do dono; o protocolo a passa e ela não é usada.

        Returns
        -------
        Value
            O valor do campo no grupo. Lido pela classe, o que só
            ferramentas fazem, é o próprio atributo.
        """
        if instance is None:
            return cast("Value", self)
        group: Any = getattr(instance, self.group)
        value: Value = getattr(group, str(self.name))
        return value
