"""As pendências de uma migração e o arquivo que as guarda.

O `migration.yaml` fica ao lado do `platform.yaml` do projeto migrado.
Uma pendência com severidade `error` impede a geração do hardware até
que o `platform apply` a resolva.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

FILE = "migration.yaml"
BLOCKING = "error"
_HEADER = (
    "# Pendências da migração deste projeto, escritas por\n"
    "# `riscv-tools project migrate`. O `platform apply` as resolve.\n"
)
Step = str | int


@dataclass(frozen=True)
class Option:
    """Um jeito de resolver uma pendência.

    Parameters
    ----------
    ident : str
        Nome curto da opção dentro da pendência.
    label : str
        O que ela faz, para mostrar.
    changes : tuple of dict or None, optional
        As operações do `platform apply`; vazio mantém o que o projeto
        novo já tem e None pede que a pessoa edite o documento.
    value : Any, optional
        O bloco de onde a edição parte, quando `changes` é None.
    """

    ident: str
    label: str
    changes: tuple[dict[str, Any], ...] | None = ()
    value: Any = None

    def as_json(self) -> dict[str, Any]:
        """Escreve a opção como o contrato."""
        listed = None if self.changes is None else list(self.changes)
        return {
            "id": self.ident,
            "label": self.label,
            "changes": listed,
            "value": self.value,
        }


@dataclass(frozen=True)
class Pending:
    """O que a migração não levou sozinha.

    Parameters
    ----------
    code : str
        O assunto, como `memory_size`.
    message : str
        O que aconteceu.
    path : tuple of (str or int), optional
        Onde no documento da plataforma; vazio fora dele.
    severity : str, optional
        `error` (impede a geração), `warning` ou `note`.
    options : tuple of Option, optional
        Os jeitos de resolver.
    subject : str, optional
        O que distingue duas pendências de mesmo código e caminho.
    """

    code: str
    message: str
    path: tuple[Step, ...] = ()
    severity: str = BLOCKING
    options: tuple[Option, ...] = ()
    subject: str = ""

    @property
    def ident(self) -> str:
        """O nome com que o `platform apply` a resolve."""
        parts = [str(step) for step in self.path]
        if self.subject:
            parts.append(self.subject)
        return f"{self.code}:{'.'.join(parts)}" if parts else self.code

    def as_json(self) -> dict[str, Any]:
        """Escreve a pendência como o contrato."""
        return {
            "id": self.ident,
            "code": self.code,
            "severity": self.severity,
            "blocking": self.severity == BLOCKING,
            "path": list(self.path) or None,
            "message": self.message,
            "options": [option.as_json() for option in self.options],
        }


def keep(label: str) -> Option:
    """Dá a opção que aceita o que o projeto novo já tem."""
    return Option("keep", label)


def setting(path: Sequence[Step], value: Any) -> dict[str, Any]:
    """Escreve uma operação `set` do `platform apply`."""
    return {"op": "set", "path": list(path), "value": value}


@dataclass(frozen=True)
class Ledger:
    """O conteúdo do `migration.yaml`.

    Parameters
    ----------
    origin : dict of {str: str}
        `project` e `board` de onde o projeto veio.
    items : tuple of dict
        As pendências abertas, na forma do contrato.
    """

    origin: dict[str, str]
    items: tuple[dict[str, Any], ...]

    @property
    def blocking(self) -> tuple[dict[str, Any], ...]:
        """As pendências que impedem a geração."""
        return tuple(i for i in self.items if i["severity"] == BLOCKING)

    def as_json(self) -> dict[str, Any]:
        """Escreve o conteúdo como o `platform show` o devolve."""
        return {"from": self.origin, "pending": list(self.items)}


def file_of(platform: Path) -> Path:
    """Localiza o arquivo de pendências de uma plataforma."""
    return platform.parent / FILE


def read(platform: Path) -> Ledger | None:
    """Lê as pendências de uma plataforma.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.

    Returns
    -------
    Ledger or None
        None quando o projeto não veio de uma migração.

    Raises
    ------
    ValueError
        Se o arquivo não é o que a migração escreve; o hardware não
        pode ser gerado sem saber o que falta.
    """
    path = file_of(platform)
    if not path.is_file():
        return None
    data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    found = cast("dict[str, Any]", data) if isinstance(data, dict) else {}
    origin, items = found.get("from"), found.get("pending")
    if not isinstance(origin, dict) or not isinstance(items, list):
        raise ValueError(f"{path}: not a migration file")
    listed = cast("list[Any]", items)
    if not all(_is_item(item) for item in listed):
        raise ValueError(f"{path}: a pending item lacks a field")
    return Ledger(
        cast("dict[str, str]", origin),
        tuple(cast("list[dict[str, Any]]", listed)),
    )


def _is_item(item: Any) -> bool:
    """Confere os campos que o resto lê de uma pendência."""
    if not isinstance(item, dict):
        return False
    fields = cast("dict[str, Any]", item)
    return {"id", "severity", "path", "message"} <= set(fields)


def write(platform: Path, ledger: Ledger) -> Path:
    """Grava as pendências ao lado da plataforma.

    Parameters
    ----------
    platform : Path
        O `platform.yaml`.
    ledger : Ledger
        O que gravar.

    Returns
    -------
    Path
        O arquivo.
    """
    path = file_of(platform)
    text = yaml.safe_dump(
        ledger.as_json(), sort_keys=False, allow_unicode=True, width=1000
    )
    path.write_text(_HEADER + text, encoding="utf-8")
    return path


def _overlaps(one: Sequence[Step], other: Sequence[Step]) -> bool:
    """Diz se um caminho está no outro."""
    shorter = min(len(one), len(other))
    return list(one[:shorter]) == list(other[:shorter])


def _written(
    item: dict[str, Any], changed: Collection[Sequence[Step]]
) -> bool:
    """Diz se uma das mudanças escreveu o que a pendência aponta."""
    path = cast("list[Step] | None", item.get("path"))
    return bool(path) and any(_overlaps(path or [], c) for c in changed)


def remaining(
    ledger: Ledger,
    resolved: Collection[str],
    changed: Collection[Sequence[Step]],
) -> Ledger:
    """Tira as pendências que um `platform apply` resolveu.

    Parameters
    ----------
    ledger : Ledger
        As pendências abertas.
    resolved : Collection of str
        Os nomes que o pedido deu por resolvidos.
    changed : Collection of sequence
        Os caminhos que o pedido escreveu.

    Returns
    -------
    Ledger
        O que continua aberto.

    Raises
    ------
    ValueError
        Se o pedido cita uma pendência que não está aberta.
    """
    known = {str(item["id"]) for item in ledger.items}
    unknown = sorted(set(resolved) - known)
    if unknown:
        raise ValueError(f"no pending item {unknown[0]!r}")
    return Ledger(
        ledger.origin,
        tuple(
            item
            for item in ledger.items
            if item["id"] not in resolved and not _written(item, changed)
        ),
    )
