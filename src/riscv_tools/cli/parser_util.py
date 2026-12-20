"""Auxiliar comum aos módulos que registram os subcomandos."""

import argparse
from collections.abc import Callable
from typing import Any


def add_command(
    sub: Any,
    func: Callable[[argparse.Namespace], None],
    name: str,
    description: str,
) -> argparse.ArgumentParser:
    """Registra um subcomando e a função que o executa.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    func : Callable
        A função cmd_* que implementa o subcomando.
    name : str
        O nome do subcomando na linha de comando.
    description : str
        A descrição de uma linha mostrada no uso.

    Returns
    -------
    argparse.ArgumentParser
        O leitor do subcomando, pronto para add_argument.
    """
    parser = sub.add_parser(name, help=description, allow_abbrev=False)
    parser.set_defaults(func=func)
    return parser


def add_group(sub: Any, name: str, description: str) -> Any:
    """Retorna os subparsers de um grupo de comandos, criado uma vez.

    Vários módulos acrescentam subcomandos ao mesmo grupo (`board`),
    então o primeiro cria o grupo e os outros o acham.

    Parameters
    ----------
    sub : Any
        Os subparsers do leitor principal.
    name : str
        O nome do grupo na linha de comando.
    description : str
        A descrição de uma linha mostrada no uso.

    Returns
    -------
    Any
        Os subparsers do grupo.
    """
    groups: dict[str, Any] = sub.__dict__.setdefault("_riscv_groups", {})
    if name not in groups:
        parser = sub.add_parser(name, help=description, allow_abbrev=False)
        groups[name] = parser.add_subparsers(
            dest=f"{name}_command", required=True
        )
    return groups[name]
