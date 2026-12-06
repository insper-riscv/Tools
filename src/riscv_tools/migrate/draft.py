"""O documento da plataforma nova, montado sobre o original.

O rascunho guarda o texto original, as operações que as regras pedem e
as pendências. Cada leitura reaplica tudo sobre o original, e o que
decorre das operações é derivado pelo mesmo código do `platform apply`.
"""

from collections.abc import Sequence
from typing import Any, cast

from riscv_tools.app_api import yaml_doc
from riscv_tools.app_api.bank_choice import place_banks
from riscv_tools.app_api.derive import Derivation, derive
from riscv_tools.migrate.pending import Pending, Step
from riscv_tools.new_project.target_data import Target


class Draft:
    """A plataforma nova enquanto as regras a montam.

    Parameters
    ----------
    text : str
        O texto do `platform.yaml` original, de onde a montagem parte.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.original = _json(yaml_doc.load(text))
        self.changes: list[yaml_doc.Change] = []
        self.pendings: list[Pending] = []
        self.removed: set[str] = set()

    def _document(self) -> Any:
        """Aplica as operações sobre o original."""
        document = yaml_doc.load(self.text)
        for change in self.changes:
            yaml_doc.apply_change(document, change)
        return document

    @property
    def current(self) -> dict[str, Any]:
        """O documento com as operações, sem as derivações."""
        return _json(self._document())

    def value(self, *path: Step) -> Any:
        """Lê um valor do documento atual; None quando não há."""
        node: Any = self.current
        for step in path:
            try:
                node = node[step]
            except KeyError, IndexError, TypeError:
                return None
        return node

    def set(self, path: Sequence[Step], value: Any) -> None:
        """Escreve um valor."""
        self.changes.append(yaml_doc.Change("set", tuple(path), value))

    def delete(self, *path: Step) -> None:
        """Apaga uma chave, se ela existe."""
        parent: Any = self.value(*path[:-1])
        if isinstance(parent, dict) and path[-1] in parent:
            self.changes.append(yaml_doc.Change("delete", tuple(path)))

    def remove_peripheral(self, name: str) -> None:
        """Tira um periférico e as linhas dele no PLIC."""
        self.delete("peripherals", name)
        self.removed.add(name)

    def add(self, item: Pending) -> None:
        """Registra uma pendência, uma vez por nome."""
        if all(done.ident != item.ident for done in self.pendings):
            self.pendings.append(item)

    def render(self, target: Target) -> str:
        """Escreve o `platform.yaml` novo.

        Parameters
        ----------
        target : Target
            Os padrões do alvo, para as derivações.

        Returns
        -------
        str
            O texto, com os comentários do original.
        """
        document = self._document()
        place_banks(document)
        touched = tuple(change.path for change in self.changes)
        derive(Derivation(document, self.original, touched, target))
        _drop_sources(document, self.removed)
        return yaml_doc.dump(document)


def _json(document: Any) -> dict[str, Any]:
    """Lê um documento como JSON."""
    return cast("dict[str, Any]", yaml_doc.to_json(document))


def _drop_sources(document: Any, removed: set[str]) -> None:
    """Tira do PLIC as linhas dos periféricos que saíram."""
    section: Any = document.get("interrupts") or {}
    listed: Any = section.get("sources")
    if not listed:
        return
    for index in reversed(range(len(listed))):
        if str(listed[index].get("name")) in removed:
            del listed[index]
